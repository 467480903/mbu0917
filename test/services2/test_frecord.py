"""离线检查右臂映射、单位、角度和缺帧处理。"""
import sys
from pathlib import Path
from types import SimpleNamespace as Obj

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "service2"))
from frecord import FRAME, extract

v = Obj(x=1, y=2, z=3)
pose = Obj(position=v, orientation=Obj(x=0, y=0, z=0.5**0.5, w=0.5**0.5))
wrench = Obj(force=v, torque=Obj(x=4, y=5, z=6))
s = Obj(frame_names=["left", FRAME], frame_poses=[None, pose],
        wrenches=[None, wrench], control_mode=3, error_code=0)
assert tuple(round(x) for x in extract(s)[:6]) == (1000, 2000, 3000, 0, 0, 90)
assert extract(s)[10:] == (1, 2, 3, 4, 5, 6, 3, 0)
s.wrenches.pop()
try:
    extract(s)
except ValueError:
    print("OK")
else:
    raise AssertionError("缺少右臂力数据时应拒绝记录")
