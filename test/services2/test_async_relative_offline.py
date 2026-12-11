"""无硬件测试，使用模拟底盘与消息接口。"""
import ast
import importlib.util
import math
from pathlib import Path
import threading
import time
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
SOURCE_ROOT = ROOT / "patch" if (ROOT / "patch").exists() else ROOT.parents[1]
PROGRAM_PATH = ROOT.parent / "a1211.py" if (ROOT / "patch").exists() else Path("/data/g2_traditional/program/a1211.py")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chassis = load("test_chassis", SOURCE_ROOT / "service2/chassis_controller.py")
api = load("test_minth", SOURCE_ROOT / "runtime2/minth.py")


def controller():
    c = chassis.ChassisController.__new__(chassis.ChassisController)
    c._relative_lock = threading.RLock()
    c._relative_cancel = threading.Event()
    c._emergency_pressed = threading.Event()
    c._relative_thread = None
    c._relative_tasks = {}
    c._relative_task = None
    c._done_states = {7, 8, 9}
    c._task_state = lambda: (0, 0, "")
    c._cancel_navi = lambda: None
    c._stop_chassis = lambda: None
    c._wait_stop = lambda: None
    return c


def client():
    c = api.G2.__new__(api.G2)
    c.timeout = 10
    c._pending_base_motion = None
    c.calls = []
    c._publish_and_wait = lambda *args, **kwargs: c.calls.append((args, kwargs)) or {}
    return c


class AsyncLifecycle(unittest.TestCase):
    def test_accept_wait_and_duplicate(self):
        c = controller()
        entered, release = threading.Event(), threading.Event()
        c.relative2_move = lambda *args, **kwargs: (entered.set(), release.wait(2))
        c.start_relative2("a", 10, 0, 0)
        self.assertTrue(entered.wait(1))
        self.assertTrue(c.start_relative2("a", 10, 0, 0))
        with self.assertRaises(RuntimeError):
            c.start_relative2("b", 10, 0, 0)
        with self.assertRaises(TimeoutError):
            c.wait_relative2("a", 0.01)
        release.set()
        self.assertTrue(c.wait_relative2("a"))
        self.assertTrue(c.wait_relative2("a"))

    def test_failure_and_unknown(self):
        c = controller()
        def fail(*args, **kwargs):
            raise RuntimeError("模拟定位失败")
        c.relative2_move = fail
        c.start_relative2("a", 10, 0, 0)
        with self.assertRaisesRegex(RuntimeError, "定位失败"):
            c.wait_relative2("a")
        with self.assertRaises(ValueError):
            c.wait_relative2("missing")

    def test_stop_and_release_emergency(self):
        c = controller()
        entered = threading.Event()
        def move(*args, **kwargs):
            entered.set()
            c._relative_cancel.wait(2)
            c._check_relative_running(time.monotonic() + 1)
        c.relative2_move = move
        c.start_relative2("a", 10, 0, 0)
        self.assertTrue(entered.wait(1))
        c.set_emergency_stop(True)
        c.set_emergency_stop(False)
        with self.assertRaises(RuntimeError):
            c.wait_relative2("a")
        c.stop()
        self.assertFalse(c._relative_thread.is_alive())

    def test_parameters_and_navigation_conflict(self):
        c = controller()
        for speed in (0, -1, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                c.start_relative2("a", 1, 0, 0, speed)
        c._task_state = lambda: (2, 1, "")
        with self.assertRaises(RuntimeError):
            c.start_relative2("a", 1, 0, 0)

    def test_other_base_commands_rejected(self):
        c = controller()
        release = threading.Event()
        c.relative2_move = lambda *args, **kwargs: release.wait(2)
        c.start_relative2("a", 10, 0, 0)
        try:
            with self.assertRaises(RuntimeError):
                c.relative_move(1, 0, 0)
            with self.assertRaises(RuntimeError):
                c.point_move2({})
        finally:
            release.set()
            c.wait_relative2("a")


class Geometry(unittest.TestCase):
    def simulate(self, dx, dy, angle, stuck=False, asynchronous=False):
        c = controller()
        pose = {"x": 0.2, "y": -0.3, "yaw": 1.48}
        c._get_current_pose = lambda: dict(pose)
        c.ctrl_dt = 0.05
        control_requests = []
        c._make_twist = lambda vx=0., vy=0., wz=0.: (vx, vy, wz)
        velocities = []
        def send(twist):
            vx, vy, wz = twist
            self.assertEqual(control_requests, [0])
            velocities.append(twist)
            if not stuck:
                yaw = pose["yaw"]
                pose["x"] += (math.cos(yaw)*vx - math.sin(yaw)*vy)*c.ctrl_dt
                pose["y"] += (math.sin(yaw)*vx + math.cos(yaw)*vy)*c.ctrl_dt
                pose["yaw"] += wz*c.ctrl_dt
        cancelled = []
        c._task_state = lambda: (2 if control_requests and not cancelled else 0, 42, "")
        c.pnc = types.SimpleNamespace(move_chassis=send, request_chassis_control=control_requests.append,
                                      cancel_task=cancelled.append)
        clock = types.SimpleNamespace(value=0.)
        clock.monotonic = lambda: clock.value
        def sleep(seconds):
            clock.value += seconds
        clock.sleep = sleep
        with patch.object(chassis, "time", clock):
            if asynchronous:
                c.start_relative2("route", dx, dy, angle, 0.05, 10, timeout=100)
                c.wait_relative2("route", 2)
                last_translation = max(i for i, (vx, vy, _) in enumerate(velocities) if vx or vy)
                self.assertTrue(all(wz == 0 for _, _, wz in velocities[:last_translation+1]))
            else:
                c.relative2_move(dx, dy, angle, 0.05, 10, timeout=100)
        self.assertEqual(cancelled, [42])
        self.assertLessEqual(max(math.hypot(v[0], v[1]) for v in velocities), 0.05000001)
        self.assertAlmostEqual(pose["x"], 0.2+dx/1000, delta=0.006)
        self.assertAlmostEqual(pose["y"], -0.3+dy/1000, delta=0.006)
        error = c._normalize_angle(pose["yaw"]-1.48-math.radians(angle))
        self.assertLess(abs(error), 0.021)

    def test_consecutive_moves_wait_for_release(self):
        c = controller()
        c.ctrl_dt = 0.001
        state = [0, 10, ""]
        cancellations = []
        def read():
            observed = tuple(state)
            if state[0] == 6:
                state[0] = 7
            return observed
        def acquire(mode):
            self.assertIn(state[0], (0, 7))
            state[0] = 2
            state[1] += 1
        def cancel(task_id):
            cancellations.append(task_id)
            state[0] = 6
        c._task_state = read
        c.pnc = types.SimpleNamespace(request_chassis_control=acquire, cancel_task=cancel)
        c._get_current_pose = lambda: {"x": 0, "y": 0, "yaw": 0}
        for segment in ("1-4", "4-5"):
            c.start_relative2(segment, 0, 0, 0)
            c.wait_relative2(segment, 2)
            self.assertEqual(state[0], 7)
        self.assertEqual(cancellations, [11, 12])

    def test_async_route_1_to_4_translates_before_turning(self):
        self.simulate(392.927, -1278.903, 3.03286, asynchronous=True)

    def test_diagonal_map_delta(self):
        self.simulate(393, -1279, 3)

    def test_zero_angle_restores_initial_heading(self):
        self.simulate(100, -100, 0)

    def test_negative_move_and_wrapped_heading(self):
        self.simulate(-300, 250, 175)

    def test_stuck_reports_timeout(self):
        with self.assertRaises(TimeoutError):
            self.simulate(100, 0, 0, stuck=True)


class ApiTests(unittest.TestCase):
    def test_async_wait_matching(self):
        c = client()
        c.底盘相对运动带速度不等待(100, 200, 30, .05, 10)
        task = c.calls[0][0][1]["task_id"]
        c.等待底盘相对运动结束()
        self.assertEqual(c.calls[1][0][1]["task_id"], task)
        self.assertIsNone(c._pending_base_motion)

    def test_timeout_keeps_task_and_blocks_navigation(self):
        c = client()
        c.底盘相对运动带速度不等待(100, 0, 0, .05, 10)
        def timeout(*args, **kwargs):
            raise api.ResponseTimeoutError("timeout")
        c._publish_and_wait = timeout
        with self.assertRaises(api.ResponseTimeoutError):
            c.等待底盘相对运动结束()
        self.assertIsNotNone(c._pending_base_motion)
        with self.assertRaises(api.G2Error):
            c.底盘地图点运动("1")

    def test_stop_clears_and_empty_wait_rejects(self):
        c = client()
        c.底盘相对运动带速度不等待(100, 0, 0, .05, 10)
        c.底盘停止()
        with self.assertRaises(api.G2Error):
            c.等待底盘相对运动结束()


class ServiceTests(unittest.TestCase):
    def service(self):
        tree = ast.parse((SOURCE_ROOT / "service2/g2.py").read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        namespace = {"json": __import__("json"), "time": time}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), "g2.py", "exec"), namespace)
        app = namespace["ServiceApplication"].__new__(namespace["ServiceApplication"])
        app.topics = {n: {"request": "/humanoid/"+n+"/request/"}
                      for n in ("base", "joint", "pose", "ee", "db")}
        app.legacy_topics = {n: n for n in ("emergency_control","joints_control",
                            "commands","positions_control","map_db_control")}
        app._emergency_pressed = threading.Event()
        app._motion_epoch = 0
        app._base_stop_epoch = 0
        app._base_dispatch_lock = threading.RLock()
        app.motion_executor = types.SimpleNamespace(calls=[])
        app.io_executor = types.SimpleNamespace(calls=[])
        for executor in (app.motion_executor, app.io_executor):
            executor.submit = lambda *args, target=executor: target.calls.append(args)
        return app

    def test_wait_uses_io_and_start_uses_motion_queue(self):
        app = self.service()
        for command in ("relative2_no_wait", "wait_relative2"):
            message = types.SimpleNamespace(topic=app.topics["base"]["request"],
                      payload=__import__("json").dumps({"cmd":command}).encode())
            app._on_message(None, None, message)
        self.assertEqual(len(app.motion_executor.calls), 1)
        self.assertEqual(len(app.io_executor.calls), 1)
        self.assertEqual(app.io_executor.calls[0][2]["cmd"], "wait_relative2")

    def test_stop_invalidates_queued_relative_start(self):
        app = self.service()
        app.controllers = {"chassis": controller()}
        app._response = lambda *a, **k: None
        for cmd in ("relative2_no_wait", "stop"):
            message = types.SimpleNamespace(topic=app.topics["base"]["request"],
                      payload=__import__("json").dumps({"cmd":cmd}).encode())
            app._on_message(None, None, message)
        queued = app.motion_executor.calls[0][2]
        with self.assertRaisesRegex(RuntimeError, "取消"):
            app._handle_base(queued)

    def test_start_ack_is_separate_from_completion_failure(self):
        app = self.service()
        c = controller()
        def fail(*args, **kwargs):
            raise RuntimeError("failed")
        c.relative2_move = fail
        app.controllers = {"chassis": c}
        events = []
        app._response = lambda *a, **k: None
        app._done = lambda *a, **k: events.append((a,k))
        app._handle_base({"cmd":"relative2_no_wait","task_id":"t",
                          "x":100,"y":0,"rotate":0})
        self.assertEqual(events[0][0][1]["cmd"], "relative2_no_wait")
        with self.assertRaisesRegex(RuntimeError, "failed"):
            app._handle_base({"cmd":"wait_relative2","task_id":"t"})

class ProgramTests(unittest.TestCase):
    def test_original_arm_actions_preserved(self):
        original_path = ROOT / "sl_pick_b1208.original.py"
        if not original_path.exists():
            self.skipTest("原程序快照仅保存在本地")
        from copy import deepcopy
        calls = []
        class Fake:
            点位偏航 = staticmethod(api.G2.点位偏航)
            相对运动到点不等待 = api.G2.相对运动到点不等待
            _require_base_idle = lambda self: None
            def __init__(self, **kwargs):
                pass
            def 读取地图点位(self, **kwargs):
                return [{"name": n, "position":[0,0,0], "orientation":[0,0,0,1]}
                        for n in ("1","4","5","6")]
            def __getattr__(self, name):
                def call(*args, **kwargs):
                    if name in ("全身关节运动","夹爪","右手坐标姿态运动","二维码纠正"):
                        calls.append((name, deepcopy(args), deepcopy(kwargs)))
                    if name == "二维码纠正":
                        return {"side":"right","frame":"base_link","controlled_point":"flange",
                                "position":[0,0,0]}
                return call
        with patch.dict("sys.modules", {"runtime2": types.SimpleNamespace(G2=Fake)}):
            exec(compile(original_path.read_text(), "original.py", "exec"), {})
            original = list(calls)
            calls.clear()
            exec(compile(PROGRAM_PATH.read_text(), "a1211.py", "exec"), {})
        self.assertEqual(original, calls)

    def test_parallel_order_and_speech(self):
        source = PROGRAM_PATH.read_text()
        calls = []
        class Fake:
            点位偏航 = staticmethod(api.G2.点位偏航)
            相对运动到点不等待 = api.G2.相对运动到点不等待
            _require_base_idle = lambda self: None
            def __init__(self, **kwargs):
                pass
            def 读取地图点位(self, **kwargs):
                return [{"name": name, "position": [i*.3, i*.2, 0],
                         "orientation": [0, 0, 0, 1]}
                        for i, name in enumerate(("1", "4", "5", "6"))]
            def __getattr__(self, name):
                def call(*args, **kwargs):
                    calls.append((name, args, kwargs))
                    if name == "二维码纠正":
                        return {"side": "right", "frame": "base_link",
                                "controlled_point": "flange", "position": [0,0,0]}
                return call
        with patch.dict("sys.modules", {"runtime2": types.SimpleNamespace(G2=Fake)}):
            exec(compile(source, "a1211.py", "exec"), {})
        self.assertEqual([a[0] for n,a,k in calls if n == "语音输出"],
                         ["从上料机抓料","往弯曲机放料","从弯曲机上拿料","往下料机放料"])
        self.assertEqual([a[0] for n,a,k in calls if n == "底盘地图点运动"], ["1","1"])
        pending, upper, completed = False, False, 0
        for name, args, kwargs in calls:
            if name == "底盘相对运动带速度不等待":
                self.assertFalse(pending)
                self.assertEqual(args[3], .05)
                pending, upper = True, False
            if pending and name == "全身关节运动":
                upper = True
            if name == "等待底盘相对运动结束":
                self.assertTrue(pending and upper)
                pending = False
                completed += 1
            if name == "二维码纠正":
                self.assertFalse(pending)
        self.assertEqual(completed, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
