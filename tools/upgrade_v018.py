from pathlib import Path
import base64
import cv2
import numpy as np
import sys

root=Path(sys.argv[1]).resolve()

def replace(path,old,new):
    p=root/path
    text=p.read_text(encoding='utf-8')
    if text.count(old)!=1: raise RuntimeError(f'Unexpected source for {path}: {old!r}')
    p.write_text(text.replace(old,new,1),encoding='utf-8')

replace('utils/window_manager.py','import sys\n','import sys\nimport os\n')
replace('utils/window_manager.py','    if not hwnd or u.IsIconic(hwnd): return None\n','''    if not hwnd or u.IsIconic(hwnd): return None
    u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype=wintypes.DWORD
    pid=wintypes.DWORD()
    if not u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid)) or pid.value==os.getpid(): return None
''')
replace('ui/main_window.py',"('Start / Pause',self.toggle),('Stop',self.stop)","('Start / Pause',self.toggle),('Start + Click',self.start_with_click),('Stop',self.stop)")
replace('ui/main_window.py','    def arm_changed(self):','''    def start_with_click(self):
        if not self.arm.get():
            self.arm.set(True)
            self.arm_changed()
        if self.arm.get() and not self.running:
            self.toggle()
    def arm_changed(self):''')
replace('ui/main_window.py','FiveM Tire Detection Pro | 0.1.7','FiveM Tire Detection Pro | 0.1.8')
replace('utils/portable.py','    if marker.exists():\n        return','''    calibration_marker = base / 'configs' / '.portable_seed_v018'
    if not calibration_marker.exists():
        for path in (bundle / 'tire').glob('calibrated_*.png'):
            dest = base / 'tire' / path.name
            if not dest.exists():
                shutil.copy2(path, dest)
        calibration_marker.touch()
    if marker.exists():
        return''')

samples = [
('rear',172,174,'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/wAALCAA4ADgBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APk0+TD91d59TTN8srhVySeAqjrWjFpIjTzL+Xyx/cHLU0yWkeRBbg+7cmoXdXOSmP8AgNK0dvKo42N6jpVWe3khbDrjPQ+tKsbTOsaKWZjgAdzXSRWsGg2gmmAkvHHB9PYVnmK4vZmkly7ckDPH0qRbRHQYlIB7ba6TwD4JPiO7ma4u2tdOsoGlvboqNsf90DPGSP5E1T8b+Em0L7PcRsyQ3amW2hl/15hHAkdQMKGPQdfyrCsUkv8ANksZklIJjUdSfStHwfYrsfUZQDtysYPr3P8ASqd7PJf6i0meN22P0HvWjZWxeCRIVO+L50I9e/8An2q3Bp8F3qunQpciOLUJVTcibijEgH5QffOM17Lfaf4c8PeE4Ipb9F8MWLtNcq5Hna1dL0RQP+WQIA75x6DceLuZ28Y6DJ4ouY8XDyu0o6hVBxsH+yExgewrzjUoJdF8Rgws0TxOGRhwRWzKpsvDqxx4ykPX3PJ/WsDSUaR8Ku4hOB3zmuw8OJPpUiTzWkd3LIflsidxkxgjI54BAP4Vzd15trIBHHLb3kUh86XdgIxyRjH3TjPvx25qXVJxJboNQnvTMIQkbSDcu3+ELzwAMDHau88L3i+HPhcI9Z068gjvWkFvN5eVfeuQxHUDBH17VxPxOntbrxQZbKVZYWVSrqeCMCtLxTaT2qXFlKAHjBBx0PoR7GsDwrNEtwIXLKZRsUoQG3k4HLcDrnt9a6HUl1LQ2+TTjatIOLpj5jP7huldd4V0nRb/AMD6Lam3db7Ur+6S4lLE7iIXCNz0wCfxNcxongbW9ZvrWCdxb2EjFriZnDEgHoBnO484rr9c8M3nh60n/sjxVP8A2ZbBZJ7W+USxKQQypjoTxnGB29RXmvh3RrnxV4juZLcQwRxAysUTbGG7KAOmT/I123h/Q38T/D6wvPMLXvlsnmMxJbaxGG/LrXlur2c+k6jNaXcLxurYZWGCDTLS6ntziGd/Jb70e47T+FezeDru0XTvB5WSPmW7dxnoyqTj64xWVovi+G20qHfcLbKqAO3WQ8c7R2+p/Kua8T+JtT8VXEei6TFL9nDfLGMkt6sx/HJJr0Dwfoi6JocdnbyETsd88vTc/wDgOgpfgvZavYeGZbDVbC4tDHcs0QlQqSrAevvmtjxr4P0zxNAFuUaK5Qfu7hB8y+x9R7V5Jrfwx8T6dKzWcUd/DnhoHAbHup/pmqFr4c8ZxSIkGkairK25T5ZABx1B6VvaF8KPE+okPqTRadB33Nvc/RV4/M16n4R8HaV4btjDbQhpX/1k0nLv+PYew4rdmtIRCVVVLGv/2Q=='),
('front',176,176,'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/wAALCAA4ADgBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APlp7ia4mWC3BLOcDHU1qJo1taRedqM25j/CDgfn3qrNqFsjbbK1UAcZC8mq8t9PIMlCPaqzsshG4YP0qN0I6GmhvWtnwwIrSzn1e5HQ+XED9Ocfyqtd3M19MZpyxHVU7AUkNv5rKC/loRnG3B9uKuCztzbhCHDg5355PTj0robrwdbWPh6xW8aebXdUYPZ2ikKsUB6SSZHGcEjkcc9jXGXcC29xIkcomiViocdGx3HtVaYBeRyK0tRKwpZ6dn5YkDP7seT/AD/Wq1pvm1RE3FUUFn9xWl5YEgjYlQeI3PQfX2rc8KSaO0zTanFJLJZqZvsq8rcMGVVT1GSR0rY8f3F5o9petf3kN14l1Xm9MRytlD/zxHox4BHZRjvz53pb+ZcLZy42T/KCezdv8KguInhkkgkXBQ45q5qZ3azOSQc9PyFbuh+FNWuJP7QeGO1tGiANxcyiNB+fNaf9ll9K1GHTwmoLGoM14MRxQrkE4L4z06iuYhuJYXVraZ7dUYMrhuQw6HIxkjP4Vduho0drKqTXpuuGZZlGG7k5BOQayNLs1l1CAvcRwor795PGQMgficD8aveO4Et/E14kZGN3boeKv/EzTW0jxtckJiKR/NjyONp5H5dPwqSHxJGskdxcxXOp3aqVH2mXbAgIIIEa9Rg+o+lJqOv3WqwLaSyRQwIci0iQRx59cDr+NTax5MkIgt0ES2WmwMCP75YMx+v7w/lWXeWd9JbW4gtJpmkk2RBUJ3EjOPfpXZWHg/VNJ04StHptzugS5v7WdAojCnhd4ycnkcYzhvSuEgtW13xPHY2kbRpPKEVQ27y0zzyeuB/Kvafid4UbxHo4ltgDf2wJiGMeYO6n+n/168IUvbzNb3MbRuhKkMMFSOxFTqv71XPIB7V1OqReVHfBRu8zTbaXgdFwozn64rvdAvUg0mG8uJYbGFowfOnYE4I/hQHJ/Ej8a4z4i+Oor+2bRdE81LLfunnkP7y4b+836cdBgAAAAVv/AAl8JnTLY6vqSFLydcRRt1jT39z+g/GvVY4pGJwCMdzXK+OPAOk+JiZmH2TUAMC4jHLezD+L+fvXlWsfDbxZpUrC2t1vox0a3cf+gnB/LNZLaV4v3NC2kamSU8sj7M+Nuc4zjpnmtHT/AAL401cqsto9tFjG65cKAPpy36V2/hr4e23h+VLu6T7feLyrMmEQ/wCyPX3P6V2Ech2hnTB9K//Z'),
('rear_angle',168,180,'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/wAALCAA4ADgBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/APkgKe5q1aWs1y2I14HVj0FW5I7O2+UkzSDr6VC079Fi2j0AxTVlKt8y4+ozT2jWcbk2gjqFGCartGEfDD/69T6Tp8t/OVUYjXl27Af41fvLhVX7BYjai8Mw6mmx2HlpHJJ92QZDDkn2z61Z06w+0Sm3tbKW/uZHCxRgnJJOMYFer3vwp0OHTXtpJWtrq1thcaleyOXjtu+1VGNzHkAd8Z9AfF9RtjZXTGESCLOULDkr2JxU17ZSDTobtjGVlUuhVs98EH0wf51p3o/sjR1t4R+9cckdSxrP0q3YyoEUu5ORjufWujSwjLz2jPEqyZKZcfK4OCB2PPoelek/BTSvDtnokXiMiefXJTIsAuGVLe2RTtac+qjJGSRzwOea07jV9L197nw7oV+1/b2RW5vrvteXDE8+6rt4A4+7j7orzDxzoohgusJtEEvGR0DAHH64/CuN08eZZFCxOGZQCeBlSf51a8Sys+pxJz8i7vof8gVpeFoLhdQjkRQojO4OTgCreuyG5OnqNLHkWtqtnD5Hyi4m6ByRyxJ9PpmsiwlufsUjS/aLiLAUoJSAMcrhT1IG76bq7H4VPrmnpe3/AIb0ODVI7hlS4ge6VZ02ZIwu7ODu9D0o8beJUv8ATdTivtKuNKvmlGIJcnhQFOGwM4Knt3rzzSVDKqGVlCyByAmc9ufSpdbJGqhjn5l5yPfNdGiMmlx3z209zangBFKwg+hPf+VdP8ILq01bx/Zxa1bBooY3e0CMQsMijIbAPPAPX2pniHwRNq50KTR547dby0UyyNx5Yj2KWA9cFenXFdfrXw+8Gx6NAkS3KamsYSG4iuCHkcAZkcHIwOpIA9ByRXlHjMXL6lF4astXu9TQS7U84g7WJ55/Hn8a6rTfhzZQzRNNqEZjUDdtTDE455rgfFthd2k+bmF4ZY+qsuMe49R71m2t40fzRswP8S54zXo3wZ1WKbxIyStHG62zlc4BZsgYHrwTW3q3iGLStM8MLE8ZJ0reGL8LuYA5x3ynT2rlfEfjuaSJoLGV5bmbCtL39lUdh7f1Oa1/h34PntM6xqySC8mHyIeTGp9f9o/pXYyWsuMwsxHuKu6/o2na5pwt72ASo65RwMMue4NeSeJPhbrNlM0ujsl/b5yq7gkq+xzwfwP4VzUXh/xXaXieXo2prMrZVkgY4P1Arc0nwB4y1cxRzW32OFBtVrl9oUZJwFGT1J7d69M8E/DnT/DzpdzN9uvgP9a6/Kh/2V7fXrXbJHGvUBfqKpXVmZGY28gU/Sv/2Q==')
]
for name,w,h,b64 in samples:
    im=cv2.imdecode(np.frombuffer(base64.b64decode(b64,validate=True),np.uint8),cv2.IMREAD_GRAYSCALE)
    if im is None or im.shape!=(56,56): raise ValueError('Invalid bundled calibration image')
    im=cv2.resize(im,(w,h),interpolation=cv2.INTER_CUBIC)
    ok,data=cv2.imencode('.png',im)
    if not ok: raise ValueError('Could not encode calibration image')
    (root/'tire'/('calibrated_'+name+'.png')).write_bytes(data.tobytes())

(root/'tests/test_v018.py').write_text('''import ctypes
import os
from unittest.mock import MagicMock
from utils import window_manager as wm
from utils.portable import prepare
from ui.main_window import App


def test_own_window_rejected(monkeypatch):
    u=MagicMock(); u.GetForegroundWindow.return_value=123; u.IsIconic.return_value=False
    def set_pid(hwnd,out):
        ctypes.cast(out,ctypes.POINTER(wm.wintypes.DWORD)).contents.value=os.getpid()
        return 1
    u.GetWindowThreadProcessId.side_effect=set_pid
    monkeypatch.setattr(wm,'user32',lambda:u)
    assert wm.active_window('FiveM') is None
    u.GetWindowTextW.assert_not_called()


def test_existing_user_gets_new_assets_once(tmp_path):
    base=tmp_path/'installed'; bundle=tmp_path/'bundle'
    (base/'configs').mkdir(parents=True); (base/'tire').mkdir()
    (bundle/'tire').mkdir(parents=True)
    (base/'configs'/'.portable_seed_v014').touch()
    (base/'configs'/'settings.json').write_bytes(b'user-settings')
    (base/'tire'/'calibrated_keep.png').write_bytes(b'custom')
    (bundle/'tire'/'calibrated_keep.png').write_bytes(b'new')
    (bundle/'tire'/'calibrated_new.png').write_bytes(b'sample')
    prepare(base,bundle)
    assert (base/'tire'/'calibrated_new.png').read_bytes()==b'sample'
    assert (base/'tire'/'calibrated_keep.png').read_bytes()==b'custom'
    assert (base/'configs'/'settings.json').read_bytes()==b'user-settings'
    (base/'tire'/'calibrated_new.png').unlink()
    prepare(base,bundle)
    assert not (base/'tire'/'calibrated_new.png').exists()


def test_start_with_click_requires_authorization():
    app=MagicMock(); app.arm.get.side_effect=[False,False]; app.running=False
    App.start_with_click(app)
    app.arm_changed.assert_called_once(); app.toggle.assert_not_called()
    app=MagicMock(); app.arm.get.side_effect=[False,True]; app.running=False
    App.start_with_click(app)
    app.arm_changed.assert_called_once(); app.toggle.assert_called_once()
''',encoding='utf-8')
print('V0.1.8 calibrated game-image assets and window selection fixes installed')
