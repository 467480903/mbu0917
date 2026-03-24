"""纯步数计算检查：不加载 GDK、不连接 MQTT、不执行运动。"""
import ast
import math
from pathlib import Path
from types import SimpleNamespace
path = Path(__file__).resolve().parents[2] / 'service2/pose_controller.py'
cls = next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.ClassDef))
fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_n_steps')
namespace = {'math': math}
exec(compile(ast.Module(body=[fn], type_ignores=[]), '<pure steps>', 'exec'), namespace)
obj = SimpleNamespace(max_step_cm=0.1, rate_hz=100, distance=math.dist)
steps = namespace['_n_steps']
assert steps(obj, [0, 0, 0], [0.1, 0, 0], speed=0.005) == 2000
assert steps(obj, [0, 0, 0], [0.1, 0, 0], speed=0.02) == 500
print('PASS: 0.005 m/s is preserved, no motion executed')
