"""离线检查右臂关节顺序、单位以及异常采样。"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "service2"))
from frecord import HEADER, right_joint_degrees

states = [{"name": f"idx6{i}_arm_r_joint{i}", "position": math.radians(-10*i),
           "motor_position": 0.0} for i in range(7, 0, -1)]
feedback = [{"name": "idx21_arm_l_joint1", "position": 0.0}] + states
assert HEADER[21:] == tuple(f"J{i}_deg" for i in range(1, 8))
assert list(map(round, right_joint_degrees({"states": feedback}))) == list(range(-10, -71, -10))
for bad in (states[1:], states + states[:1], [dict(states[0], position=math.nan)] + states[1:]):
    try:
        right_joint_degrees({"states": bad})
    except ValueError:
        continue
    raise AssertionError("应拒绝关节数据缺失、重复或非有限值")
print("OK")
