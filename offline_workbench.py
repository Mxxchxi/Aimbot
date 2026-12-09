"""Offline COCO workbench. Uses stored images/videos, never emits input."""
import copy, json, math, os, tempfile, time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk
import cv2
import statistics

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

def benchmark(path):
    cap=cv2.VideoCapture(str(path)); result={str(n):[] for n in (160,240,320,480,0)}
    try:
        for _ in range(30):
            ok,f=cap.read()
            if not ok: break
            h,w=f.shape[:2]
            for n in (160,240,320,480,0):
                t=time.perf_counter()
                a,b=min(n,w),min(n,h)
                crop=f if n==0 else f[(h-b)//2:(h-b)//2+b,(w-a)//2:(w-a)//2+a]
                gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
                cv2.Canny(cv2.GaussianBlur(gray,(3,3),0),50,150)
                result[str(n)].append((time.perf_counter()-t)*1000)
    finally: cap.release()
    if not result['0']: raise ValueError('No readable video frames')
    return dict(frames=len(result['0']),scope='Offline preprocessing only; no inference',median_ms={k:statistics.median(v) for k,v in result.items()})

class Workbench:
    def __init__(self,parent):
        self.win=parent; self.d=None; self.path=None; self.index=0; self.undo=[]; self.selected=None; self.photo=None
        bar=ttk.Frame(parent); bar.pack(fill='x')
        for label,fn in [('Open COCO',self.open),('Save as',self.save),('Undo',self.back),('Validate',self.check),('Evaluate JSON',self.eval),('Video benchmark',self.bench)]:
            ttk.Button(bar,text=label,command=lambda f=fn:self.guard(f)).pack(side='left',padx=2)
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
        p=filedialog.askopenfilename(title='Recorded video')
        if p:self.show(benchmark(p))

def attach(app):
    tab=ttk.Frame(app.tabs,padding=8)
    app.tabs.add(tab,text='Offline Workbench')
    Workbench(tab)

def self_test():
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
