"""只测试姿态转换，不加载 GDK、不发送 MQTT、不运动。"""
import ast
import sys
from pathlib import Path
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'service2'))
from database_controller import DatabaseController as DB
tree = ast.parse((root / 'service2/g2.py').read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ServiceApplication')
fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '_pose_for_database')
fn.decorator_list = []
namespace = {'DatabaseController': DB}
exec(compile(ast.Module(body=[fn], type_ignores=[]), '<pure helper>', 'exec'), namespace)
for sign in (1, -1):
    pose = {'position': [1, 2, 3], 'orientation': [0.6 * sign, 0, 0, -0.8 * sign]}
    value = namespace['_pose_for_database'](pose)
    assert value == DB._normalize_position_value(pose, 'left')
    assert abs(value['rx'] + 0.6) < 1e-12
    assert abs(DB._recover_quat(value)[3] - 0.8) < 1e-12
print('PASS: positive/negative quaternion signs round-trip without motion')
