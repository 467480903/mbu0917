"""G2-side live telemetry with default shadow inference. No movement on import."""

import argparse
import fcntl
import hashlib
import signal
import socket
import sys
import time
import uuid
from pathlib import Path

import numpy as np

from common import (
    IDENTITY,
    PORT,
    PROFILE,
    ROOT,
    R,
    check_reply,
    context,
    encode,
    read_line,
    require,
    score,
    tip,
)

BASE = Path("/data/g2_traditional/frecord")
META = BASE / "right_arm_20260324_234044_175779_tcp/calibration.json"
sys.path.append(str(ROOT.parent))


class Sensors:
    def __init__(self, robot):
        self.robot = robot
        self.last_stamp = 0
        self.last_motion = None
        self.changed = time.monotonic()

    def sample(self):
        from frecord import extract

        s = self.robot.get_motion_control_status()
        received = time.monotonic()
        x = extract(s)
        raw = dict(
            xyz_mm=list(x[:3]),
            rpy_deg=list(x[3:6]),
            q_xyzw=list(x[6:10]),
            wrench=list(x[10:16]),
        )
        if raw != self.last_motion:
            self.last_motion = raw
            self.changed = received
        body = self.robot.get_whole_body_status()
        pedal = self.robot.get_chassis_power_state()
        chest = self.robot.get_chest_power_state()
        joints = self.robot.get_joint_states()
        stamp = int(joints["timestamp"])
        now = time.time_ns()
        blocked = []
        flags = dict(
            pedal=int(pedal.emergency_stop_pedal_state),
            pedal_fault=int(pedal.emergency_stop_pedal_fault_state),
            button=int(chest.emergency_stop_button_req),
            button_fault=int(chest.emergency_stop_button_fault_state),
            motion_error=int(s.error_code),
            collision=bool(s.collision_pairs_1 or s.collision_pairs_2),
        )
        for k in [
            "right_arm_error",
            "left_arm_error",
            "waist_error",
            "lift_error",
            "chassis_error",
            "right_end_error",
            "right_arm_estop",
            "left_arm_estop",
        ]:
            flags[k] = int(body[k])
        blocked.extend(k for k, v in flags.items() if v)
        if int(s.control_mode) != 3:
            blocked.append("control_mode")
        if not 0 <= now - stamp <= 100_000_000 or stamp <= self.last_stamp:
            blocked.append("joint_timestamp")
        self.last_stamp = stamp
        if received - self.changed > 0.12:
            blocked.append("unchanged_motion")
        arm = [j for j in joints["states"] if "_arm_r_joint" in j["name"]]
        if len(arm) != 7 or any(
            j["error_code"]
            or not np.isfinite(j["velocity"])
            or abs(j["velocity"]) > 0.35
            for j in arm
        ):
            blocked.append("joint_state")
        return dict(
            flange=raw,
            robot_ns=now,
            joint_ns=stamp,
            control_mode=int(s.control_mode),
            arm_control=bool(body["right_arm_control"]),
            flags=flags,
            blocked=blocked,
        )


class Baseline:
    def __init__(self):
        self.samples = []
        self.open = True
        self.recent = []

    def update(self, tcp):
        z = tcp["xyz_mm"][2]
        self.open = self.open and z > 783
        if self.open and z < 795:
            self.samples = (self.samples + [tcp["wrench"][2]])[-96:]
        ref = (
            float(np.median(self.samples))
            if len(self.samples) >= 5
            else R["fallback_fz"]
        )
        val = score(tcp, ref)
        self.recent = (self.recent + [val])[-5:]
        return val, len(self.recent) == 5 and min(self.recent) >= 0.70


def exchange(sock, stream, req):
    sock.sendall(encode(req))
    reply = read_line(stream)
    tcp = tip(req["flange"])
    action = check_reply(reply, req["id"], tcp["xyz_mm"][2])
    return tcp, action, reply


def run(args, sensors, executor=None):
    print(333444)
    live = executor is not None
    require(live == args.execute, "execution mismatch")
    mode = "execute" if live else "shadow"
    sid = uuid.uuid4().hex
    policy = Baseline()
    print("mode", mode, "session", sid, flush=True)
    ctx = context()
    with (
        socket.create_connection((args.host, PORT), timeout=2) as raw,
        ctx.wrap_socket(raw, server_hostname="ppo-laptop") as sock,
        sock.makefile("rb") as stream,
    ):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(0.060 if live else 1.0)
        deadline = time.monotonic()
        i = 0
        while args.count == 0 or i < args.count:
            i += 1
            time.sleep(max(0, deadline - time.monotonic()))
            start = time.monotonic()
            if live:
                require(start - deadline < 0.025, "loop delay")
            packet = sensors.sample()
            # print(111222)
            # print(packet["blocked"])
            req = dict(**packet, id=f"{sid}/{i}", mode=mode, profile=IDENTITY)
            tcp, a, reply = exchange(sock, stream, req)
            elapsed = time.monotonic() - start
            val, held = policy.update(tcp)
            if live or i == 1 or i % 10 == 0 or i == args.count:
                print(
                    encode(
                        dict(
                            step=i,
                            elapsed_ms=round(elapsed * 1000, 2),
                            tcp=tcp,
                            delta=a.tolist(),
                            blocked=packet["blocked"],
                            # blocked=0,
                            score=val,
                            held=held,
                        )
                    )
                    .decode()
                    .strip(),
                    flush=True,
                )
            if live:
                if held:
                    print("5 frames at goal, no more commands")
                    break
                executor.apply(packet, tcp, a, start)
            deadline += 0.1
            if not live and time.monotonic() > deadline:
                deadline = time.monotonic() + 0.1


def main():
    print('mainmain')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", default="10.42.1.102")
    p.add_argument(
        "--count",
        type=int,
        help="shadow default 100, 0 continuous. execute default 1, maximum 96",
    )
    p.add_argument(
        "--execute", action="store_true", help="locally supervised, right arm only"
    )
    args = p.parse_args()
    if args.count is None:
        args.count = 1 if args.execute else 100
    require(
        args.count >= 0 and (not args.execute or 1 <= args.count <= 96), "invalid count"
    )
    require(
        hashlib.sha256(META.read_bytes()).hexdigest() == PROFILE["calibration"],
        "wrong calibration",
    )
    import agibot_gdk as gdk
    print('6666666666666')
    with (ROOT / ".active").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(gdk.gdk_init() == gdk.GDKRes.kSuccess, "GDK init")
        try:
            signal.signal(signal.SIGINT, signal.default_int_handler)
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            sensors = Sensors(gdk.Robot())
            time.sleep(2)
            print('bbbbbbbbbbbbbbb')
            if args.execute:
                from supervised import Executor

                with Executor(sensors, gdk) as driver:
                    print('xdxdxdxd')
                    driver.arm(args.count)
                    print('ddddddddddddd')
                    run(args, sensors, driver)
            else:
                print('ccccccccccccc')
                run(args, sensors)
        finally:
            gdk.gdk_release()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, Exception) as exc:
        sys.exit(f"Stopped, no retries. {type(exc).__name__} {exc}")
