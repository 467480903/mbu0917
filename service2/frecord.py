#!/usr/bin/env python3
"""每 100 ms 记录 G2 右臂法兰位姿、六维力和 J1～J7 关节角度，按 Ctrl+C 停止。"""

import argparse
import csv
import math
import os
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

FRAME = "arm_r_end_link"
RIGHT_JOINTS = tuple(f"idx{60+i}_arm_r_joint{i}" for i in range(1, 8))
DIRECTORY = Path("/data/g2_traditional/frecord")
PERIOD_NS = 100_000_000
HEADER = (
    "robot_time", "elapsed_s", "frame",
    "x_mm", "y_mm", "z_mm", "rx_deg", "ry_deg", "rz_deg",
    "qx", "qy", "qz", "qw",
    "Fx_N", "Fy_N", "Fz_N", "Mx_Nm", "My_Nm", "Mz_Nm",
    "control_mode", "error_code",
    "J1_deg", "J2_deg", "J3_deg", "J4_deg", "J5_deg", "J6_deg", "J7_deg",
)


def angles(x, y, z, w):
    """四元数转角度，旋转顺序 Rz(rz) Ry(ry) Rx(rx)。"""
    norm = math.hypot(x, y, z, w)
    if abs(norm - 1) > 0.001:
        raise ValueError("末端姿态四元数无效")
    x, y, z, w = (v / norm for v in (x, y, z, w))
    pitch = max(-1.0, min(1.0, 2 * (w*y - z*x)))
    if abs(pitch) >= 1 - 1e-12:
        return 0.0, math.copysign(90.0, pitch), math.degrees(2 * math.atan2(z, w))
    return (
        math.degrees(math.atan2(2 * (w*x + y*z), 1 - 2 * (x*x + y*y))),
        math.degrees(math.asin(pitch)),
        math.degrees(math.atan2(2 * (w*z + x*y), 1 - 2 * (y*y + z*z))),
    )


def extract(status):
    """按帧名从同一个运控状态取位姿和力，保留 GDK 的原始力分量。"""
    names = list(status.frame_names)
    poses, wrenches = status.frame_poses, status.wrenches
    if names.count(FRAME) != 1 or not len(names) == len(poses) == len(wrenches):
        raise ValueError(f"右臂帧无法匹配，帧名 {names}，位姿 {len(poses)}，六维力 {len(wrenches)}")
    i = names.index(FRAME)
    p, q = poses[i].position, poses[i].orientation
    f, m = wrenches[i].force, wrenches[i].torque
    xyz = (p.x * 1000, p.y * 1000, p.z * 1000)
    quat = (q.x, q.y, q.z, q.w)
    wrench = (f.x, f.y, f.z, m.x, m.y, m.z)
    if not all(map(math.isfinite, xyz + quat + wrench)):
        raise ValueError("右臂位姿或六维力包含非有限值")
    return (*xyz, *angles(*quat), *quat, *wrench, status.control_mode, status.error_code)


def right_joint_degrees(joint_states):
    """按关节名匹配 J1～J7，将 GDK 关节反馈 position 从弧度转为度。"""
    positions = {}
    for state in joint_states.get("states") or ():
        name = state.get("name")
        if name not in RIGHT_JOINTS:
            continue
        value = state.get("position")
        if name in positions or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"右臂关节 {name} 的反馈重复或无效")
        positions[name] = math.degrees(value)
    missing = [name for name in RIGHT_JOINTS if name not in positions]
    if missing:
        raise ValueError(f"缺少右臂关节反馈 {missing}")
    return tuple(positions[name] for name in RIGHT_JOINTS)


def record(robot, stream, count):
    writer = csv.writer(stream)
    writer.writerow(HEADER)
    stream.flush()
    written = missed = failures = 0
    start = deadline = time.monotonic_ns()
    try:
        while not count or written < count:
            delay = deadline - time.monotonic_ns()
            if delay > 0:
                time.sleep(delay / 1e9)
            now = time.monotonic_ns()
            stamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
            try:
                # 两个只读接口在同一采样周期内连续调用。
                status = robot.get_motion_control_status()
                joints = robot.get_joint_states()
                row = extract(status) + right_joint_degrees(joints)
            except (RuntimeError, ValueError) as exc:
                failures += 1
                if failures == 1:
                    print(f"读取异常，跳过该次采样：{exc}", file=sys.stderr)
                if failures >= 50:
                    raise RuntimeError("连续 50 次读取失败，已停止记录") from exc
            else:
                failures = 0
                writer.writerow((stamp, f"{(now-start)/1e9:.6f}", FRAME, *row))
                stream.flush()
                written += 1
            # 固定时间基准，超时时跳过过期采样点，避免连续补写伪造的历史数据。
            step = (time.monotonic_ns() - deadline) // PERIOD_NS + 1
            deadline += step * PERIOD_NS
            missed += step - 1
    except KeyboardInterrupt:
        pass
    print(f"已记录 {written} 行，调度超时跳过 {missed} 次", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=0, help="记录行数，默认持续记录")
    args = parser.parse_args()
    if args.count < 0:
        parser.error("--count 不能为负数")
    # 在独立进程中加载机器人厂商环境，不依赖启动终端的 shell 配置。
    if os.environ.get("FRECORD_GDK_READY") != "1":
        os.execv("/bin/bash", [
            "bash", "-c",
            'source /home/agi/app/env.sh /home/agi/app >/dev/null && '
            'export FRECORD_GDK_READY=1 && exec /usr/bin/python3 -B "$@"',
            "frecord", str(Path(__file__).resolve()), *sys.argv[1:],
        ])
    import agibot_gdk as gdk

    DIRECTORY.mkdir(parents=True, exist_ok=True)
    if gdk.gdk_init() != gdk.GDKRes.kSuccess:
        raise RuntimeError("GDK 初始化失败")
    try:
        robot = gdk.Robot()
        time.sleep(2)  # 等待运控状态到达
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        path = DIRECTORY / f"right_arm_{datetime.now():%Y%m%d_%H%M%S_%f}.csv"
        with path.open("x", newline="", encoding="utf-8") as stream:
            print(f"开始记录 {path}，按 Ctrl+C 停止", flush=True)
            record(robot, stream, args.count)
    finally:
        gdk.gdk_release()


if __name__ == "__main__":
    main()
