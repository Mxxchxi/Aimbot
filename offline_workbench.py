"""Offline COCO workbench. Uses stored images/videos, never emits input."""
import copy, json, math, os, tempfile, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk
import cv2
import statistics
import ctypes
import logging
import queue
import threading

import numpy as np
import psutil

VERSION = "V0.21"
LOG = logging.getLogger("tire.offline")

def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def iou(a,b):
    x,y,w,h=a; X,Y,W,H=b
    inter=max(0,min(x+w,X+W)-max(x,X))*max(0,min(y+h,Y+H)-max(y,Y))
    return inter/(w*h+W*H-inter)

def validate(d):
    errors=[]; warnings=[]; maps={}
    for key in ('images','categories','annotations'):
        rows=d[key]
        if not isinstance(rows,list): raise ValueError(key+' must be a list')
        ids=[r['id'] for r in rows]
        if any(type(i) is not int for i in ids) or len(set(ids))!=len(ids): errors.append(key+': invalid/duplicate IDs')
        maps[key]={r['id']:r for r in rows}
    for im in d['images']:
        if any(type(im[k]) is not int or im[k]<=0 for k in ('width','height')): errors.append('Invalid image size: '+str(im['id']))
        if im.get('annotation_status')!='complete': warnings.append('Coverage not verified: '+str(im['id']))
    names=[c['name'].strip().casefold() for c in d['categories']]
    if not all(names) or len(set(names))!=len(names): errors.append('Invalid or duplicate category names')
    for a in d['annotations']:
        try:
            im=maps['images'][a['image_id']]
            if a['category_id'] not in maps['categories']: raise ValueError('Unknown category')
            b=a['bbox']
            if len(b)!=4 or not all(type(v) in (int,float) and math.isfinite(v) for v in b): raise ValueError('Invalid coordinates')
            x,y,w,h=b
            if min(x,y)<0 or min(w,h)<=0 or x+w>im['width']+1e-6 or y+h>im['height']+1e-6: raise ValueError('Out of bounds')
            if not math.isclose(a['area'],w*h,rel_tol=1e-6,abs_tol=1e-6): raise ValueError('Invalid area')
            if a.get('iscrowd',0)!=0 or a.get('segmentation'): raise ValueError('Only non-crowd bounding boxes supported')
        except (ValueError,KeyError,TypeError) as e: errors.append('Annotation '+str(a.get('id'))+': '+str(e))
    return dict(errors=errors,warnings=warnings,images=len(d['images']),annotations=len(d['annotations']),categories=len(d['categories']))

def evaluate(d,p,threshold=.5,confidence=.25):
    if not 0<threshold<=1 or not 0<=confidence<=1: raise ValueError('Invalid thresholds')
    r=validate(d)
    if r['errors']: raise ValueError(str(r['errors']))
    ims={x['id']:x for x in d['images']}; cats={x['id']:x['name'] for x in d['categories']}
    for a in p:
        im=ims[a['image_id']]; x,y,w,h=a['bbox']
        if a['category_id'] not in cats or not all(math.isfinite(z) for z in (x,y,w,h,a['score'])) or min(x,y)<0 or min(w,h)<=0 or x+w>im['width'] or y+h>im['height'] or not 0<=a['score']<=1: raise ValueError('Invalid prediction')
    partial=bool(r['warnings']); used=set(); counts={k:[0,0,0,0,[]] for k in cats}
    for a in sorted(p,key=lambda x:-x['score']):
        if a['score']<confidence: continue
        c=counts[a['category_id']]
        best,gid=max(((iou(a['bbox'],b['bbox']),b['id']) for b in d['annotations'] if b['image_id']==a['image_id'] and b['category_id']==a['category_id'] and b['id'] not in used),default=(0,None))
        if best>=threshold: used.add(gid); c[0]+=1; c[4].append(best)
        elif ims[a['image_id']].get('annotation_status')=='complete': c[1]+=1
        else: c[3]+=1
    for a in d['annotations']:
        if a['id'] not in used: counts[a['category_id']][2]+=1
    def metrics(c):
        t,f,n,u,ious=c
        return dict(tp=t,fp=f,fn=n,unknown=u,precision=None if partial or not t+f else t/(t+f),recall=t/(t+n) if t+n else None,f1=None if partial or not 2*t+f+n else 2*t/(2*t+f+n),mean_iou=statistics.mean(ious) if ious else None)
    total=[sum(c[i] for c in counts.values()) for i in range(4)]+[[v for c in counts.values() for v in c[4]]]
    return dict(partial_annotations=partial,overall=metrics(total),per_class={cats[k]:metrics(c) for k,c in counts.items()},iou_threshold=threshold,confidence=confidence)

def center_roi(width, height):
    if width <= 0 or height <= 0:
        raise ValueError("Invalid source dimensions")
    crop_width, crop_height = min(320, width), min(320, height)
    return ((width - crop_width) // 2, (height - crop_height) // 2,
            crop_width, crop_height)


def source_point(roi, x, y):
    left, top, width, height = roi
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Point outside ROI")
    return left + x, top + y


class NvidiaUsage(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


def gpu_sampler():
    if os.name != "nt":
        return None
    system_dir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    try:
        nvml = ctypes.CDLL(str(system_dir / "nvml.dll"))
        if nvml.nvmlInit_v2() != 0:
            return None
        device = ctypes.c_void_p()
        if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(device)) != 0:
            nvml.nvmlShutdown()
            return None
        return nvml, device
    except (OSError, AttributeError):
        return None


def benchmark(path, stop=None, preview=None, *, frame_limit=None):
    process = psutil.Process()
    process.cpu_percent()
    peak_rss = process.memory_info().rss
    cap = cv2.VideoCapture(str(path))
    gpu = gpu_sampler()
    gpu_samples = 0
    gpu_total = 0
    decoded = processed = preview_frames = 0
    decode_seconds = processing_seconds = 0.0
    mean_ms = 0.0
    latency_sample = []
    rss = peak_rss
    source = region = buffers = None
    started = time.perf_counter()
    preview_at = started
    sample_at = started
    try:
        if not cap.isOpened():
            raise ValueError("Cannot open recorded video")
        while (stop is None or not stop.is_set()) and (frame_limit is None or processed < frame_limit):
            before = time.perf_counter()
            ok, frame = cap.read()
            captured = time.perf_counter()
            if not ok:
                break
            decoded += 1
            decode_seconds += captured - before
            height, width = frame.shape[:2]
            if source != (width, height):
                source = (width, height)
                region = center_roi(width, height)
                left, top, crop_width, crop_height = region
                buffers = [np.empty((crop_height, crop_width), dtype=np.uint8) for _ in range(3)]
                LOG.info("Application Version=%s Source Resolution=%s ROI Resolution=%s origin=%s",
                         VERSION, source, region[2:], region[:2])
            gray, blurred, edges = buffers
            roi = frame[top:top + crop_height, left:left + crop_width]
            cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY, dst=gray)
            cv2.GaussianBlur(gray, (3, 3), 0, dst=blurred)
            cv2.Canny(blurred, 50, 150, edges=edges)
            finished = time.perf_counter()
            duration = finished - captured
            processing_seconds += duration
            processed += 1
            elapsed_ms = duration * 1000
            mean_ms += (elapsed_ms - mean_ms) / processed
            latency_sample.append(elapsed_ms)
            if len(latency_sample) > 4096:
                del latency_sample[:2048]
            if preview is not None and finished >= preview_at:
                preview(edges.copy(), source, region)
                preview_frames += 1
                preview_at = finished + 1 / 15
            if finished >= sample_at:
                rss = process.memory_info().rss
                peak_rss = max(peak_rss, rss)
                if gpu is not None:
                    nvml, device = gpu
                    usage = NvidiaUsage()
                    if nvml.nvmlDeviceGetUtilizationRates(device, ctypes.byref(usage)) == 0:
                        gpu_total += usage.gpu
                        gpu_samples += 1
                sample_at = finished + 1
    finally:
        cap.release()
        if gpu is not None:
            gpu[0].nvmlShutdown()
    stopped = stop is not None and stop.is_set()
    if not processed and not stopped:
        raise ValueError("No readable video frames")
    elapsed = time.perf_counter() - started
    rss = process.memory_info().rss
    latency_sample.sort()
    report = dict(application_version=VERSION, source_resolution=source,
                  roi_resolution=region[2:] if region else None,
                  roi_origin=source_point(region, 0, 0) if region else None,
                  frames=processed,
                  scope="Offline preprocessing only", stopped=stopped,
                  capture_fps=decoded / decode_seconds if decode_seconds else 0,
                  processing_fps=processed / processing_seconds if processing_seconds else 0,
                  average_latency_ms=mean_ms,
                  p95_latency_ms=latency_sample[math.ceil(.95 * len(latency_sample)) - 1] if latency_sample else None,
                  p95_sample_frames=len(latency_sample),
                  wall_time_seconds=elapsed, throughput_fps=processed / elapsed,
                  preview_generated_fps=preview_frames / elapsed,
                  cpu_usage_percent=process.cpu_percent(),
                  gpu_usage_percent=gpu_total / gpu_samples if gpu_samples else None,
                  gpu_scope="NVIDIA device 0 utilization" if gpu_samples else "Unavailable",
                  gpu_samples=gpu_samples,
                  ram_usage_mb=rss / 2**20, sampled_peak_ram_mb=max(peak_rss, rss) / 2**20)
    LOG.info("Offline benchmark: %s", json.dumps(report))
    return report


class Workbench:
    def __init__(self,parent):
        self.win=parent; self.d=None; self.path=None; self.index=0; self.undo=[]; self.selected=None; self.photo=None
        bar=ttk.Frame(parent); bar.pack(fill='x')
        for label,fn in [('Open COCO',self.open),('Save as',self.save),('Undo',self.back),('Validate',self.check),('Evaluate JSON',self.eval),('Video benchmark',self.bench)]:
            ttk.Button(bar,text=label,command=lambda f=fn:self.guard(f)).pack(side='left',padx=2)
        ttk.Button(bar, text='Stop benchmark', command=self.stop_benchmark).pack(side='left', padx=2)
        self.benchmark_stop = None
        self.benchmark_preview = None
        self.rendered_previews = 0
        self.preview_window = None
        parent.bind('<Destroy>', lambda event: self.stop_benchmark() if event.widget is parent else None)
        nav=ttk.Frame(parent); nav.pack(fill='x')
        ttk.Button(nav,text='Previous',command=lambda:self.guard(lambda:self.move(-1))).pack(side='left')
        ttk.Button(nav,text='Next',command=lambda:self.guard(lambda:self.move(1))).pack(side='left')
        self.caption=tk.StringVar(value='Open a local COCO JSON to begin')
        ttk.Label(nav,textvariable=self.caption).pack(side='left',padx=8)
        self.category=ttk.Combobox(nav,state='readonly',width=22); self.category.pack(side='right')
        ttk.Button(nav,text='Add class',command=lambda:self.guard(self.add_class)).pack(side='right')
        body=ttk.Frame(parent); body.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(body,bg='#101820',width=650,height=420); self.canvas.pack(side='left',fill='both',expand=True)
        self.list=tk.Listbox(body,width=30,exportselection=False); self.list.pack(side='right',fill='y')
        self.list.bind('<<ListboxSelect>>',self.select)
        self.canvas.bind('<ButtonPress-1>',self.start)
        self.canvas.bind('<ButtonRelease-1>',lambda e:self.guard(lambda:self.finish(e)))
        self.canvas.bind('<Configure>',lambda e:self.guard(self.draw))
        actions=ttk.Frame(parent); actions.pack(fill='x')
        for label,fn in [('Delete box',self.delete),('Edit coordinates',self.edit),('Mark image complete',self.complete)]:
            ttk.Button(actions,text=label,command=lambda f=fn:self.guard(f)).pack(side='left')
        self.output=tk.Text(parent,height=6,wrap='word'); self.output.pack(fill='x')
    def guard(self,fn):
        try: fn()
        except Exception as e: messagebox.showerror('Offline tools',str(e),parent=self.win.winfo_toplevel())
    def show(self,d):
        self.output.delete('1.0','end'); self.output.insert('end',json.dumps(d,indent=2,ensure_ascii=False))
    def open(self):
        p=filedialog.askopenfilename(filetypes=[('COCO JSON','*.json')])
        if not p:return
        d=load(p); r=validate(d)
        if r['errors'] or not d['images']: raise ValueError(str(r['errors']) or 'No images')
        self.d=d; self.path=Path(p).resolve(); self.index=0; self.undo=[]; self.refresh()
    def im(self): return self.d['images'][self.index]
    def refresh(self):
        self.category['values']=[str(c['id'])+': '+c['name'] for c in self.d['categories']]
        if self.category['values']: self.category.current(0)
        self.selected=None; self.draw()
    def draw(self):
        if self.d is None:return
        im=self.im(); root=self.path.parent; p=(root/im['file_name']).resolve()
        if not p.is_relative_to(root): raise ValueError('Image outside dataset folder')
        with Image.open(p) as source:
            if source.size!=(im['width'],im['height']): raise ValueError('Image dimension mismatch')
            self.scale=min(max(1,self.canvas.winfo_width())/source.width,max(1,self.canvas.winfo_height())/source.height)
            pic=source.convert('RGB').resize((max(1,int(source.width*self.scale)),max(1,int(source.height*self.scale))))
        self.photo=ImageTk.PhotoImage(pic); self.canvas.delete('all'); self.canvas.create_image(0,0,anchor='nw',image=self.photo)
        self.rows=[a for a in self.d['annotations'] if a['image_id']==im['id']]
        self.list.delete(0,'end')
        for a in self.rows:
            x,y,w,h=a['bbox']; s=self.scale
            self.canvas.create_rectangle(x*s,y*s,(x+w)*s,(y+h)*s,outline='#4be5a5',width=2)
            self.canvas.create_text(x*s,y*s,anchor='sw',text=str(a['id']),fill='yellow')
            self.list.insert('end',str(a['id'])+' | class '+str(a['category_id']))
        self.caption.set(f"{self.index+1}/{len(self.d['images'])} | {im['file_name']} | {len(self.rows)} boxes")
    def snapshot(self): self.undo.append(copy.deepcopy(self.d))
    def back(self):
        if self.undo:self.d=self.undo.pop(); self.refresh()
    def move(self,n):
        if self.d:self.index=max(0,min(len(self.d['images'])-1,self.index+n)); self.refresh()
    def start(self,e): self.origin=(e.x,e.y)
    def finish(self,e):
        if self.d is None or not self.category.get():return
        im=self.im(); x,y=self.origin; s=self.scale
        x1,x2=sorted((x/s,e.x/s)); y1,y2=sorted((y/s,e.y/s))
        x1,x2=[max(0,min(im['width'],v)) for v in (x1,x2)]; y1,y2=[max(0,min(im['height'],v)) for v in (y1,y2)]
        if min(x2-x1,y2-y1)<2:return
        self.snapshot(); w=x2-x1; h=y2-y1
        self.d['annotations'].append(dict(id=max([a['id'] for a in self.d['annotations']]+[0])+1,image_id=im['id'],category_id=int(self.category.get().split(':')[0]),bbox=[x1,y1,w,h],area=w*h,iscrowd=0))
        im['annotation_status']='partial'; self.draw()
    def select(self,e):
        sel=self.list.curselection()
        self.selected=self.rows[sel[0]] if sel else None
    def delete(self):
        if self.selected:
            self.snapshot(); self.d['annotations'].remove(self.selected); self.im()['annotation_status']='partial'; self.selected=None; self.draw()
    def edit(self):
        if not self.selected:return
        value=simpledialog.askstring('Coordinates','x,y,width,height',initialvalue=','.join(map(str,self.selected['bbox'])))
        if value is None:return
        b=list(map(float,value.split(',')))
        if len(b)!=4:raise ValueError('Four coordinates required')
        d=copy.deepcopy(self.d); a=next(a for a in d['annotations'] if a['id']==self.selected['id']); a.update(bbox=b,area=b[2]*b[3])
        r=validate(d)
        if r['errors']:raise ValueError(str(r['errors']))
        self.snapshot(); self.d=d; self.im()['annotation_status']='partial'; self.selected=None; self.draw()
    def complete(self):
        if self.d and messagebox.askyesno('Coverage','Have all objects of the selected classes been reviewed in this image?'):
            self.snapshot(); self.im()['annotation_status']='complete'
    def add_class(self):
        if not self.d:return
        n=simpledialog.askstring('Class','Category name')
        if not n:return
        if n.strip().casefold() in [c['name'].strip().casefold() for c in self.d['categories']] or not n.strip():raise ValueError('Invalid class name')
        self.snapshot(); self.d['categories'].append(dict(id=max([c['id'] for c in self.d['categories']]+[0])+1,name=n.strip()))
        for im in self.d['images']:im['annotation_status']='partial'
        self.refresh()
    def check(self):
        if self.d:self.show(validate(self.d))
    def save(self):
        if not self.d:return
        r=validate(self.d)
        if r['errors']:raise ValueError(str(r['errors']))
        p=filedialog.asksaveasfilename(initialdir=self.path.parent,initialfile='annotations_reviewed.json',defaultextension='.json')
        if not p:return
        p=Path(p).resolve()
        if p.parent!=self.path.parent or p==self.path:raise ValueError('Save a new JSON beside the original')
        fd,tmp=tempfile.mkstemp(dir=p.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(self.d,f,indent=2,ensure_ascii=False,allow_nan=False)
            os.replace(tmp,p)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        self.show(r)
    def eval(self):
        if not self.d:raise ValueError('Open ground truth first')
        p=filedialog.askopenfilename(title='Prediction JSON',filetypes=[('JSON','*.json')])
        if p:self.show(evaluate(self.d,load(p)))
    def bench(self):
        if self.benchmark_stop is not None:
            return
        p = filedialog.askopenfilename(title='Recorded video')
        if not p:
            return
        stop = self.benchmark_stop = threading.Event()
        results = queue.SimpleQueue()
        previews = queue.Queue(maxsize=1)
        self.rendered_previews = 0
        self.benchmark_started = time.perf_counter()
        if self.preview_window is not None:
            self.preview_window.destroy()
        self.preview_window = tk.Toplevel(self.win)
        self.preview_window.title('Offline video preview')
        self.preview_window.protocol('WM_DELETE_WINDOW', self.close_preview)
        self.preview_label = ttk.Label(self.preview_window)
        self.preview_label.pack()
        self.preview_caption = ttk.Label(self.preview_window, text='Reading video')
        self.preview_caption.pack()

        def publish(edges, source, roi):
            try:
                previews.put_nowait((edges, source, roi))
            except queue.Full:
                pass

        def run():
            try:
                results.put((benchmark(p, stop, publish), None))
            except Exception as error:
                LOG.exception("Offline benchmark failed (%s)", VERSION)
                results.put((None, str(error)))

        threading.Thread(target=run, name='offline-video-benchmark', daemon=True).start()
        self.win.after(25, self.poll_benchmark, results, previews)

    def stop_benchmark(self):
        if self.benchmark_stop is not None:
            self.benchmark_stop.set()

    def close_preview(self):
        self.stop_benchmark()
        self.preview_window.destroy()
        self.preview_window = None
        self.benchmark_preview = None

    def poll_benchmark(self, results, previews):
        try:
            edges, (width, height), (_, _, roi_width, roi_height) = previews.get_nowait()
        except queue.Empty:
            pass
        else:
            if self.preview_window is not None:
                self.render_preview(edges, width, height, roi_width, roi_height)
        try:
            report, error = results.get_nowait()
        except queue.Empty:
            self.win.after(25, self.poll_benchmark, results, previews)
            return
        self.benchmark_stop = None
        if error is not None:
            if self.preview_window is not None:
                self.close_preview()
            messagebox.showerror('Offline benchmark', error, parent=self.win.winfo_toplevel())
            return
        report['preview_fps'] = self.rendered_previews / (time.perf_counter() - self.benchmark_started)
        LOG.info("Offline preview FPS=%s", report['preview_fps'])
        self.show(report)

    def render_preview(self, edges, width, height, roi_width, roi_height):
        self.benchmark_preview = ImageTk.PhotoImage(Image.fromarray(edges), master=self.preview_window)
        self.preview_label.configure(image=self.benchmark_preview)
        self.preview_caption.configure(text=f'Source {width}×{height} | ROI {roi_width}×{roi_height}')
        self.rendered_previews += 1


def attach(app):
    tab=ttk.Frame(app.tabs,padding=8)
    app.tabs.add(tab,text='Offline Workbench')
    Workbench(tab)

def self_test():
    roi = center_roi(1920, 1080)
    assert roi == (800, 380, 320, 320)
    assert source_point(roi, 319, 319) == (1119, 699)
    assert center_roi(123, 101) == (0, 0, 123, 101)
    d=dict(images=[dict(id=1,width=100,height=100,annotation_status='complete')],categories=[dict(id=1,name='object')],annotations=[dict(id=1,image_id=1,category_id=1,bbox=[10,10,20,20],area=400,iscrowd=0)])
    assert not validate(d)['errors']
    p=[dict(image_id=1,category_id=1,bbox=[10,10,20,20],score=.9)]
    assert evaluate(d,p)['overall']['f1']==1
    assert evaluate(d,p+p)['overall']['fp']==1
    d['images'][0]['annotation_status']='partial'
    assert evaluate(d,p)['overall']['precision'] is None
    d['annotations'][0]['bbox']=[90,90,20,20]
    assert validate(d)['errors']
    return True
