"""Locally supervised bounded right-arm execution only. No remote arming."""

import json
import os
import sys
import threading
import time

import numpy as np
from scipy.spatial.transform import Rotation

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
            "positions/control",
            "map/control",
            "modbus/control",
        ]
        self.client.subscribe([("/humanoid/" + k, 1) for k in topics])
        self.client.loop_start()

    def check(self):
        require(
            self.ready
            and not self.stop.is_set()
            and self.client.is_connected()
            and time.monotonic() - self.heartbeat < 0.65,
            "console interlock",
        )
        require(not (ROOT / "STOP").exists(), "manual stop")

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


def envelope(tcp):
    p = vector(tcp["xyz_mm"], 3)
    w = vector(tcp["wrench"], 6)
    require(
        775 <= p[2] <= 840 and np.linalg.norm(p[:2] - NUT[:2]) < 6,
        "outside local workspace",
    )
    require(
        (rotation(tcp["q_xyzw"]) * REF.inv()).magnitude() < np.deg2rad(12),
        "orientation",
    )
    require(
        np.linalg.norm(w[:3]) < 7 and abs(w[2]) < 5 and np.linalg.norm(w[3:]) < 1.3,
        "wrench limit",
    )


def close_to(measured, expected):
    gap = np.linalg.norm(np.subtract(measured["xyz_mm"], expected["xyz_mm"]))
    angle = (
        rotation(measured["q_xyzw"]) * rotation(expected["q_xyzw"]).inv()
    ).magnitude()
    require(gap < 1.5 and angle < np.deg2rad(0.8), "tracking deviation")


def waypoint(tcp, action, fraction):
    # One global scale preserves the direction and the relative translation/rotation.
    scale = max(
        1.0, np.linalg.norm(action[:3]) / 1.0, np.linalg.norm(action[3:]) / 0.20
    )
    delta = action * (fraction / scale)
    p, q = flange_target(tcp, delta)
    target = dict(
        xyz_mm=(np.asarray(tcp["xyz_mm"]) + delta[:3]).tolist(),
        q_xyzw=(
            Rotation.from_euler("xyz", delta[3:], degrees=True)
            * rotation(tcp["q_xyzw"])
        )
        .as_quat()
        .tolist(),
        wrench=tcp["wrench"],
    )
    envelope(target)
    return p, q, target


class Executor:
    def __init__(self, sensors, gdk):
        self.sensors = sensors
        self.gdk = gdk
        self.console = Console()
        self.authorized = False

    def __enter__(self):
        self.console.start()
        return self

    def __exit__(self, *exc):
        self.authorized = False
        self.console.close()

    def inspect(self, packet):
        self.console.check()
        require(not packet["blocked"], "device interlock: " + str(packet["blocked"]))
        tcp = tip(packet["flange"])
        envelope(tcp)
        return tcp

    def arm(self, count):
        require(
            sys.stdin.isatty() and os.isatty(1), "local interactive terminal required"
        )
        time.sleep(0.6)
        first = self.sensors.sample()
        start = self.inspect(first)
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
        self.console.check()
        now = self.sensors.sample()
        require(not now["arm_control"], "right arm occupied")
        self.expected = self.inspect(now)
        close_to(self.expected, start)
        self.authorized = True
        self.expires = time.monotonic() + 2 + count * 0.1

    def apply(self, packet, tcp, a, start):
        require(self.authorized, "not armed")
        self.inspect(packet)
        close_to(tcp, self.expected)
        require(time.monotonic() - start < 0.05, "late reply")
        # No queued trajectories. Recheck feedback and console before every 20 ms command.
        origin = max(time.monotonic(), start + 0.015)
        for j in range(3):
            time.sleep(max(0, origin + 0.02 * j - time.monotonic()))
            p, q, target = waypoint(tcp, a, (j + 1) / 3)
            fresh = self.sensors.sample()
            measured = self.inspect(fresh)
            close_to(measured, tcp)
            ep = self.gdk.EndEffectorPose()
            ep.group = self.gdk.EndEffectorControlGroup.kRightArm
            ep.life_time = 0.02
            pose = ep.right_end_effector_pose
            pose.position.x, pose.position.y, pose.position.z = map(float, p)
            (
                pose.orientation.x,
                pose.orientation.y,
                pose.orientation.z,
                pose.orientation.w,
            ) = map(float, q)
            self.console.check()
            require(
                time.monotonic() < min(start + 0.098, self.expires), "expired frame"
            )
            require(
                self.sensors.robot.end_effector_pose_control(ep) == 0,
                "GDK command rejected",
            )
            self.expected = target
        time.sleep(0.02)
        close_to(self.inspect(self.sensors.sample()), self.expected)
