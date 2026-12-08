from pathlib import Path
import json
import sys

root=Path(sys.argv[1]).resolve()

def replace(path, old, new):
    p=root/path
    text=p.read_text(encoding='utf-8')
    if text.count(old)!=1:
        raise RuntimeError(f'Unexpected source for {path}: {old!r}')
    p.write_text(text.replace(old,new,1),encoding='utf-8')

replace('utils/config_manager.py', 'preview_fps=30,', 'preview_fps=30, analysis_width=640, analysis_height=480,')
replace('utils/config_manager.py', 'preview_fps=(1,60),', 'preview_fps=(1,60), analysis_width=(0,4096), analysis_height=(0,4096),')
replace('utils/config_manager.py', "    r=c['roi']", "    if bool(c['analysis_width']) != bool(c['analysis_height']): raise ValueError('Both analysis dimensions must be zero or positive')\n    r=c['roi']")
p=root/'configs/default.json'; c=json.loads(p.read_text(encoding='utf-8')); c.update(analysis_width=640,analysis_height=480); p.write_text(json.dumps(c,indent=2)+'\n',encoding='utf-8')
replace('detectors/template_detector.py', '    def detect(self,frame,templates,c,*,aim_point=None,require_aim=False):\n', '''    def detect(self,frame,templates,c,*,aim_point=None,require_aim=False):
        # A bounded, centered analysis region avoids scanning unnecessary pixels.
        # Results remain in original frame coordinates; full-frame mode is 0,0.
        h,w=frame.shape[:2]
        cw,ch=c.get('analysis_width',0),c.get('analysis_height',0)
        if not cw or not ch or (cw>=w and ch>=h):
            return self._detect_region(frame,templates,c,aim_point=aim_point,require_aim=require_aim)
        cw,ch=min(cw,w),min(ch,h)
        x,y=(w-cw)//2,(h-ch)//2
        point=None if aim_point is None else (aim_point[0]-x,aim_point[1]-y)
        if point is not None and not (0<=point[0]<cw and 0<=point[1]<ch): point=None
        matches=self._detect_region(frame[y:y+ch,x:x+cw],templates,c,aim_point=point,require_aim=require_aim)
        def translate(m):
            a,b,u,v=m.box
            return Match(m.name,m.confidence,(a+x,b+y,u,v),m.priority)
        self.last_candidates=[translate(m) for m in self.last_candidates]
        return [translate(m) for m in matches]

    def _detect_region(self,frame,templates,c,*,aim_point=None,require_aim=False):
''')
p=root/'ui/main_window.py'; text=p.read_text(encoding='utf-8'); text=text.replace('FiveM Tire Detection Pro | 0.1.6','FiveM Tire Detection Pro | 0.1.7'); text=text.replace('ROI: x,y,width,height (relative to client); 0,0,0,0 = full client.', 'ROI: x,y,width,height; analysis width/height: centered search, both 0 = full ROI.'); p.write_text(text,encoding='utf-8')
(root/'tests/test_analysis_region.py').write_text('''import hashlib
import cv2
import numpy as np
import pytest
from core.template_manager import Template
from detectors.template_detector import Detector
from utils.config_manager import validate


def fixture():
    rng=np.random.default_rng(17)
    im=rng.integers(0,256,(28,32),dtype=np.uint8)
    t=Template('sample.png',hashlib.sha256(im.tobytes()).hexdigest(),im,im.nbytes)
    f=np.zeros((500,700),np.uint8)
    f[236:264,334:366]=im
    return f,t


def test_region_coordinate_translation():
    f,t=fixture()
    c=validate(dict(scale_min=1,scale_max=1,analysis_width=200,analysis_height=160))
    d=Detector(); matches=d.detect(f,[t],c)
    assert matches[0].box==(334,236,32,28)
    assert d.last_candidates[0].box==matches[0].box


def test_full_frame_switch():
    f,t=fixture(); f[:]=0; f[10:38,20:52]=t.image
    c=validate(dict(scale_min=1,scale_max=1,analysis_width=200,analysis_height=160))
    assert not Detector().detect(f,[t],c)
    c.update(analysis_width=0,analysis_height=0)
    assert Detector().detect(f,[t],c)[0].box==(20,10,32,28)


def test_invalid_region_pair():
    with pytest.raises(ValueError): validate(dict(analysis_width=0,analysis_height=480))


def test_small_image_is_not_cropped():
    f,t=fixture(); f=f[200:300,300:400]
    c=validate(dict(scale_min=1,scale_max=1))
    assert Detector().detect(f,[t],c)[0].box==(34,36,32,28)
''',encoding='utf-8')
print('V0.1.7 centered analysis region installed')
