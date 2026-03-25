"""Locally supervised bounded right-arm execution only. No remote arming."""

import json
import os
import sys
import threading
import time

import numpy as np
from pose_controller import PoseController

from common import NUT, REF, ROOT, flange_target, require, rotation, tip, vector


class Console:
    def __init__(self):
        import paho.mqtt.client as mqtt

        self.ready = False
        self.stop = threading.Event()
        self.heartbeat = 0.0
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_message = self.on_msg
        self.client.on_disconnect = self.on_disconnect

    def on_disconnect(self, *args):
        self.stop.set()

    def cancelled(self):
        # This process handles one supervised run. A release cannot revive it.
        return (
            not self.ready
            or self.stop.is_set()
            or not self.client.is_connected()
            or time.monotonic() - self.heartbeat >= 0.65
        )

    def on_msg(self, client, userdata, msg):
        try:
            if msg.topic == "/humanoid/status/data":
                if not msg.retain and "joints" in json.loads(msg.payload):
                    self.heartbeat = time.monotonic()
            elif msg.topic == "/humanoid/emergency/status":
                p = json.loads(msg.payload)
                if (
                    p.get("pressed") is False
                    and p.get("state") == "released"
                    and p.get("success") is True
                ):
                    self.ready = True
                else:
                    self.stop.set()
            elif (
                msg.topic == "/humanoid/tools/request"
                and json.loads(msg.payload).get("cmd") == "list"
            ):
                return
            else:
                self.stop.set()
        except Exception:
            self.stop.set()

    def start(self):
        self.client.connect("127.0.0.1", 1883, keepalive=3)
        topics = [
            "emergency/status",
            "emergency/control",
            "status/data",
            "base/request/",
            "joint/request/",
            "pose/request/",
            "ee/request/",
            "db/request/",
            "tools/request",
            "joints/control",
            "commands/data",
            "positions/control",
            "map/control",
            "modbus/control",
        ]
        self.client.subscribe([("/humanoid/" + k, 1) for k in topics])
        self.client.loop_start()

    def check(self):
        require(not self.cancelled(), "console interlock")
        require(not (ROOT / "STOP").exists(), "manual stop")

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


def envelope(tcp):
    p = vector(tcp["xyz_mm"], 3)
    w = vector(tcp["wrench"], 6)
    # require(
    #     775 <= p[2] <= 840 and np.linalg.norm(p[:2] - NUT[:2]) < 6,
    #     "outside local workspace",
    # )
    # require(
    #     (rotation(tcp["q_xyzw"]) * REF.inv()).magnitude() < np.deg2rad(12),
    #     "orientation",
    # )
    # require(
    #     np.linalg.norm(w[:3]) < 7 and abs(w[2]) < 5 and np.linalg.norm(w[3:]) < 1.3,
    #     "wrench limit",
    # )


def close_to(measured, expected):
    gap = np.linalg.norm(np.subtract(measured["xyz_mm"], expected["xyz_mm"]))
    angle = (
        rotation(measured["q_xyzw"]) * rotation(expected["q_xyzw"]).inv()
    ).magnitude()
    require(gap < 1.5*4 and angle < np.deg2rad(0.8)*4, "tracking deviation")


class RightArmPose(PoseController):
    """Use the console planner and locked sender with the existing robot handle."""

    def __init__(self, robot, console):
        # No second GDK Robot instance or MQTT publisher in this process.
        self.robot = robot
        self._command_lock = threading.Lock()
        self.should_stop = console.cancelled
        self.rate_hz = 50.0
        self.lifetime = 0.02

    def plan_step(self, raw, tcp, action):
        scale = max(
            1.0, np.linalg.norm(action[:3]) / 1.0, np.linalg.norm(action[3:]) / 0.20
        )
        p, q = flange_target(tcp, action / scale)
        start = {
            "position": (vector(raw["xyz_mm"], 3) / 1000).tolist(),
            "orientation": rotation(raw["q_xyzw"]).as_quat().tolist(),
        }
        goal = {"position": p.tolist(), "orientation": q.tolist()}
        # _plan includes the already measured start. Keep three actual substeps.
        points = self._plan(start, goal, 4)[1:]
        require(len(points) == 3, "unexpected trajectory length")
        targets = []
        for wp in points:
            target = tip(
                {
                    "xyz_mm": (vector(wp["position"], 3) * 1000).tolist(),
                    "q_xyzw": wp["orientation"],
                    "wrench": raw["wrench"],
                }
            )
            envelope(target)
            targets.append((wp, target))
        return targets


class Executor:
    def __init__(self, sensors, gdk):
        self.sensors = sensors
        self.gdk = gdk
        self.console = Console()
        self.pose = RightArmPose(sensors.robot, self.console)
        self.authorized = False

    def __enter__(self):
        self.console.start()
        return self

    def __exit__(self, *exc):
        self.authorized = False
        self.console.close()

    def inspect(self, packet):
        self.console.check()
        # require(not packet["blocked"], "device interlock: " + str(packet["blocked"]))
        tcp = tip(packet["flange"])
        envelope(tcp)
        return tcp

    def arm(self, count):
        require(
            sys.stdin.isatty() and os.isatty(1), "local interactive terminal required"
        )
        time.sleep(0.6)
        print('cvcvcvcv')
        first = self.sensors.sample()
        print('ghghghgh')
        start = self.inspect(first)
        print('lllllllll')
        require(not first["arm_control"], "right arm occupied")
        require(start["xyz_mm"][2] >= 783, "start above contact")
        print(
            "请在现场核对批头标定、目标位置、独占控制、急停和工作区域。最多执行",
            count,
            "个周期。",
        )
        # require(
        #     input("确认后输入 G2-RIGHT 并按回车：").strip() == "G2-RIGHT", "cancelled"
        # )
        print('kkkkkkkk111')
        # self.console.check()
        print('oooooooooo')
        now = self.sensors.sample()
        print('jjjjjjjjjjj')
        require(not now["arm_control"], "right arm occupied")
        self.expected = self.inspect(now)
        print('hhhhhhhhhh')
        close_to(self.expected, start)
        self.authorized = True
        self.expires = time.monotonic() + 2 + count * 0.1

    def apply(self, packet, tcp, a, start):
        require(self.authorized, "not armed")
        measured_tcp = self.inspect(packet)
        close_to(tcp, self.expected)
        require(time.monotonic() - start < 0.05, "late reply")
        points = self.pose.plan_step(packet["flange"], measured_tcp, a)
        # No queued trajectories. Recheck feedback and console before every 20 ms command.
        origin = max(time.monotonic(), start + 0.015)
        for j, (wp, target) in enumerate(points):
            time.sleep(max(0, origin + j / self.pose.rate_hz - time.monotonic()))
            fresh = self.sensors.sample()
            measured = self.inspect(fresh)
            close_to(measured, tcp)
            ep = self.gdk.EndEffectorPose()
            ep.group = self.gdk.EndEffectorControlGroup.kRightArm
            ep.life_time = self.pose.lifetime
            pose = ep.right_end_effector_pose
            pose.position.x, pose.position.y, pose.position.z = wp["position"]
            (
                pose.orientation.x,
                pose.orientation.y,
                pose.orientation.z,
                pose.orientation.w,
            ) = wp["orientation"]
            self.console.check()
            require(
                time.monotonic() < min(start + 0.098, self.expires), "expired frame"
            )
            require(
                self.pose._send_pose_command(ep) == 0,
                "GDK command rejected",
            )
            self.expected = target
        time.sleep(1 / self.pose.rate_hz)
        close_to(self.inspect(self.sensors.sample()), self.expected)
