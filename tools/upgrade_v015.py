from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()

def replace(path, old, new):
    p = root / path
    source = p.read_text(encoding='utf-8')
    if source.count(old) != 1:
        raise RuntimeError(f'Unexpected source for {path}: {old[:80]!r}')
    p.write_text(source.replace(old, new, 1), encoding='utf-8')

replace('core/engine.py', 'from utils.window_manager import active_window,region', 'from utils.window_manager import active_window,region\nfrom utils.telemetry import diagnostic_line')
replace('core/engine.py', 'last_armed=False; last_reason=None', 'last_armed=False; last_reason=None; last_log=-1e9; last_log_armed=None')
replace('core/engine.py', "                    self.publish(dict(state='NO_TEMPLATES' if not active else 'WINDOW_INACTIVE',loaded=len(templates),active=len(active),errors=len(manager.errors),backend=cap.backend,count=count,clicks=clicks)); self.stop_event.wait(.15); continue", """                    state='NO_TEMPLATES' if not active else 'WINDOW_INACTIVE'
                    armed=self.armed.is_set()
                    if state!=last_reason or armed!=last_log_armed or now-last_log>=2:
                        self.log.info(diagnostic_line(state,armed,0,clicks,c,len(templates),len(active),cap.backend))
                        last_reason,last_log_armed,last_log=state,armed,now
                    self.publish(dict(state=state,armed=armed,reason=state,confirmed_frames=0,required_frames=c['frames'],loaded=len(templates),active=len(active),errors=len(manager.errors),backend=cap.backend,count=count,clicks=clicks)); self.stop_event.wait(.15); continue""")
replace('core/engine.py', "                if reason!=last_reason:\n                    self.log.info('State=%s armed=%s confirmed_frames=%s clicks=%s',reason,armed,gate.present,clicks); last_reason=reason", """                if reason!=last_reason or armed!=last_log_armed or now-last_log>=2:
                    self.log.info(diagnostic_line(reason,armed,gate.present,clicks,c,len(templates),len(active),cap.backend,bounds,box,aim,candidate,elapsed))
                    last_reason,last_log_armed,last_log=reason,armed,now""")
(root/'utils/telemetry.py').write_text('''"""Read-only diagnostics. Coordinates are relative to capture unless labelled."""

def diagnostic_line(state, armed, frames, clicks, c, loaded, active, backend,
                    bounds=None, roi=None, point=None, candidate=None, ms=None):
    confidence = 'n/a' if candidate is None else f'{candidate.confidence:.4f}'
    name = None if candidate is None else candidate.name
    box = None if candidate is None else candidate.box
    threshold = c['confidence'] if candidate is None else c['templates'].get(name, {}).get('threshold', c['confidence'])
    timing = 'n/a' if ms is None else f'{ms:.2f}'
    return (f'State={state} armed={armed} confirmed_frames={frames}/{c["frames"]} '
            f'clicks={clicks} templates={active}/{loaded} backend={backend} '
            f'client_screen={bounds} roi_screen={roi} point_roi={point} '
            f'candidate={name!r} candidate_box_roi={box} confidence={confidence} '
            f'threshold={threshold:.4f} processing_ms={timing}')
''',encoding='utf-8')
replace('replay.py', 'def review(source, output, samples=12, width=480, height=360):', 'def review(source, output, samples=12, width=480, height=360, *, base=None, config=None):')
replace('replay.py', "        c=load(BASE/'configs'/'settings.json'); templates=TemplateManager(BASE/'tire').reload(); detector=Detector()", "        base=Path(base) if base is not None else BASE\n        c=load(base/'configs'/'settings.json') if config is None else config\n        templates=TemplateManager(base/'tire').reload(); detector=Detector()")
replace('replay.py', "            rows.append(dict(frame=idx,time_s=round(idx/fps,3),visual_match=bool(matches),candidate=m.name if m else '',confidence=round(m.confidence,4) if m else '',processing_ms=round(ms,2),preview=name))", "            rows.append(dict(frame=idx,time_s=round(idx/fps,3),visual_match=bool(matches),candidate=m.name if m else '',confidence=round(m.confidence,4) if m else '',processing_ms=round(ms,2),preview=name,roi_x=x,roi_y=y,roi_width=cw,roi_height=ch,point_roi=aim,candidate_box_roi=m.box if m else '',threshold=c['templates'].get(m.name,{}).get('threshold',c['confidence']) if m else c['confidence']))")
replace('replay.py', "'processing_ms','preview']);writer.writeheader()", "'processing_ms','preview','roi_x','roi_y','roi_width','roi_height','point_roi','candidate_box_roi','threshold']);writer.writeheader()")
(root/'ui/offline_tools.py').write_text('''"""Offline review and a manual mouse event tester. Never emits OS input."""
import copy
import queue
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from replay import review


def open_video(app):
    app.stop()
    if app.engine.thread and app.engine.thread.is_alive():
        return messagebox.showinfo('Video replay', 'Engine is stopping. Open the video again after it stops.')
    if getattr(app, '_review_thread', None) and app._review_thread.is_alive():
        return messagebox.showinfo('Video replay', 'A review is already running.')
    source = filedialog.askopenfilename(filetypes=[('Videos','*.mp4 *.avi *.mov *.mkv'),('All files','*.*')])
    if not source:
        return
    output = app.base / 'reports' / ('replay_' + str(time.time_ns()))
    cfg = copy.deepcopy(app.c)
    messages = queue.Queue()
    app.tabs.select(app.diag)
    app.diag_text.delete('1.0','end')
    app.diag_text.insert('end','Offline review: 12 sampled frames; centered 480 x 360 crop (or smaller for small videos). No mouse input.\\n')
    def worker():
        try:
            rows = review(source, output, samples=12, base=app.base, config=cfg)
            messages.put((rows, None))
        except Exception as exc:
            messages.put((None, str(exc)))
    def poll():
        if app.closing:
            return
        try:
            rows, error = messages.get_nowait()
        except queue.Empty:
            app.root.after(200,poll)
            return
        if error:
            app.diag_text.insert('end', 'ERROR: ' + error + '\\n')
            return
        count = sum(r['visual_match'] for r in rows)
        app.diag_text.insert('end', f'Sampled: {len(rows)} | Visual matches: {count} | Not an accuracy measurement.\\n')
        for row in rows:
            app.diag_text.insert('end', f"{row['time_s']:.2f}s | {row['candidate'] or 'no candidate'} | score {row['confidence']} | {row['processing_ms']:.1f} ms\\n")
        app.diag_text.insert('end', f'CSV and annotated previews: {output}\\n')
    app._review_thread = threading.Thread(target=worker, daemon=True)
    app._review_thread.start()
    app.root.after(100,poll)


def manual_mouse_test(app):
    app.stop()
    win = tk.Toplevel(app.root)
    win.title('Manual mouse input test')
    win.geometry('420x240')
    ttk.Label(win,text='Click the test area manually. No game input is generated.',wraplength=380).pack(padx=16,pady=12)
    count = tk.IntVar(value=0)
    target = ttk.Label(win,text='CLICK HERE',anchor='center',relief='ridge',padding=24)
    target.pack(fill='both',expand=True,padx=16,pady=8)
    target.bind('<ButtonRelease-1>',lambda _event: count.set(count.get()+1))
    ttk.Label(win,textvariable=count).pack(pady=4)
    ttk.Button(win,text='Close',command=win.destroy).pack(pady=8)
''',encoding='utf-8')
replace('ui/main_window.py', 'from utils.window_manager import active_window', 'from utils.window_manager import active_window\nfrom ui.offline_tools import open_video,manual_mouse_test')
replace('ui/main_window.py', 'FiveM Tire Detection Pro | 0.1.4', 'FiveM Tire Detection Pro | 0.1.5')
replace('ui/main_window.py', "('Open logs',self.show_logs)", "('Open logs',self.show_logs),('Video replay',lambda:open_video(self)),('Manual mouse test',lambda:manual_mouse_test(self))")
(root/'tests/test_telemetry.py').write_text('''from utils.telemetry import diagnostic_line
from utils.config_manager import validate
from detectors.template_detector import Match


def test_diagnostics_without_candidate():
    line=diagnostic_line('WINDOW_INACTIVE',False,0,0,validate({}),31,31,'mock')
    assert 'confidence=n/a' in line and 'armed=False' in line and 'templates=31/31' in line


def test_diagnostics_candidate_coordinates():
    c=validate({'templates':{'a.png':{'threshold':.91}}})
    line=diagnostic_line('SCANNING',False,1,0,c,31,30,'mock',(0,0,1920,1080),(100,100,480,360),(240,180),Match('a.png',.92,(10,20,30,40)),12.3)
    assert 'confidence=0.9200' in line and 'threshold=0.9100' in line
    assert 'candidate_box_roi=(10, 20, 30, 40)' in line and 'processing_ms=12.30' in line
''',encoding='utf-8')
print('V0.1.5 diagnostic upgrade applied')
