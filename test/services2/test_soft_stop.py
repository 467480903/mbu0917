"""纯模拟测试：不导入 GDK、不连接 MQTT、不触发设备运动。"""
import ast
import threading
from pathlib import Path
from types import SimpleNamespace

def method(filename, classname, name):
    root = Path(__file__).parent
    path = root / filename
    if not path.exists():
        path = root.parents[1] / 'service2' / filename
    tree = ast.parse(path.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == classname)
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, 'exec'), scope)
    return scope[name]

def test_pose_gate():
    sent = []
    obj = SimpleNamespace(_command_lock=threading.Lock(), should_stop=lambda: False,
                          robot=SimpleNamespace(end_effector_pose_control=sent.append))
    send = method('pose_controller.py', 'PoseController', '_send_pose_command')
    send(obj, 'before')
    obj.should_stop = lambda: True
    try:
        send(obj, 'after')
    except InterruptedError:
        pass
    else:
        raise AssertionError('急停必须中断')
    assert sent == ['before']

def test_old_queue_after_release():
    calls = []
    obj = SimpleNamespace(_emergency_pressed=threading.Event(), _motion_epoch=2,
                          _motion_context=threading.local())
    check = method('g2.py', 'ServiceApplication', '_motion_cancelled')
    obj._motion_cancelled = lambda: check(obj)
    obj._reject_motion_while_emergency = lambda *args: calls.append('cancelled')
    obj._dispatch_safely = lambda *args: calls.append('executed')
    dispatch = method('g2.py', 'ServiceApplication', '_dispatch_motion')
    dispatch(obj, 'pose', {}, 1)
    dispatch(obj, 'pose', {}, 2)
    assert calls == ['cancelled', 'executed']
    obj._motion_context.epoch = 1
    assert check(obj), '松开急停也不能恢复旧轨迹'
    obj._motion_context.epoch = 2
    obj._emergency_pressed.set()
    assert check(obj)

if __name__ == '__main__':
    test_pose_gate()
    test_old_queue_after_release()
    print('PASS: command gate, cancelled queue, stale trajectory, pressed state')
