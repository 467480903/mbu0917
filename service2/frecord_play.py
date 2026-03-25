#!/usr/bin/env python3
"""离线分析 frecord 记录，生成独立的动作 CSV 和静态网页回放数据。"""

import argparse
import csv
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as R
import xml.etree.ElementTree as ET

DEFAULT = Path("/data/g2_traditional/frecord/right_arm_20260324_234044_175779.csv")
WEB = Path(__file__).resolve().parents[1] / "web"
# 本次记录的完整动作低点在 889～910 mm，段间一次浅降最低为 941.6 mm。
LOW_MM = 920.0
STROKE_MM = 35.0


def cycles(t, z):
    """以高度谷底为中心，向两侧寻找相邻高点。长等待只保留约 0.6 s。"""
    lows = find_peaks(-z, height=-LOW_MM, prominence=STROKE_MM)[0]
    highs = find_peaks(z, prominence=20.0)[0]
    result = []
    for k in lows:
        i = highs.searchsorted(k)
        left = highs[i - 1] if i else np.argmax(z[:k])
        right = highs[i] if i < len(highs) else k + np.argmax(z[k:])
        if min(z[left], z[right]) - z[k] < STROKE_MM:
            continue
        if result:
            left = max(left, result[-1][2] + 1)
        if left >= k:
            raise ValueError("识别到重叠的动作，需检查高度曲线")
        descent = left + np.flatnonzero(z[left : k + 1] < z[left] - 2)[0]
        if t[descent] - t[left] > 2:
            left = np.searchsorted(t, t[descent] - 0.6)
        if min(z[left], z[right]) - z[k] < STROKE_MM:
            raise ValueError("下压或回升行程不足")
        result.append((int(left), int(k), int(right)))
    return result


# 从 G2 的 URDF 获取腰部到右臂末端的变换，腰部关节仅用于显示估计。
def chain(urdf):
    joints = {j.find("child").get("link"): j for j in ET.parse(urdf).findall("joint")}
    link = "arm_r_end_link"
    result = []
    while link != "base_link":
        j = joints[link]
        orig = j.find("origin")
        vec = lambda x: np.fromstring(x, sep=" ")
        axis = vec(j.find("axis").get("xyz")) if j.get("type") != "fixed" else None
        result.append(
            (vec(orig.get("xyz")), R.from_euler("xyz", vec(orig.get("rpy"))), axis)
        )
        link = j.find("parent").get("link")
    return result[::-1]


def forward(links, angles):
    origin = np.zeros(3)
    rot = R.identity()
    it = iter(angles)
    for offset, basis, axis in links:
        origin = origin + rot.apply(offset)
        rot = rot * basis
        if axis is not None:
            rot = rot * R.from_rotvec(np.asarray(next(it))[..., None] * axis)
    return origin, rot


def fit(urdf, xyz, q, joints):
    links = chain(urdf)
    local, rot = forward(links[5:], np.radians(joints.T))

    observed = R.from_quat(q)

    def residual(waist):
        p, r = forward(links[:5], waist)
        delta = (p + r.apply(local)) * 1000 - xyz
        angular = ((r * rot).inv() * observed).as_rotvec()
        return np.r_[delta.ravel(), 80 * angular.ravel()]

    bounds = ([-1.0821, 0, -1.919, -0.436, -3.04], [0, 2.6529, 1.117, 0.436, 3.04])
    waist = least_squares(residual, [-0.5, 1, -0.5, 0, 0], bounds=bounds).x
    delta = residual(waist)[: xyz.size].reshape(xyz.shape)
    errors = np.linalg.norm(delta, axis=1)
    return dict(
        waist=waist.tolist(),
        median_mm=float(np.median(errors)),
        max_mm=float(errors.max()),
    )


def analyze(source, web):
    raw = source.read_bytes()
    lines = raw.decode("utf-8-sig").splitlines(keepends=True)
    reader = csv.DictReader(io.StringIO("".join(lines)))
    records = list(reader)
    if len(records) + 1 != len(lines) or len(reader.fieldnames) != 28:
        raise ValueError("需要每行一条记录的 28 列 frecord 文件")
    if any(r["frame"] != "arm_r_end_link" or int(r["error_code"]) for r in records):
        raise ValueError("存在非右臂帧或运控异常")

    def matrix(names):
        values = np.array([[float(row[key]) for key in names] for row in records])
        if not np.isfinite(values).all():
            raise ValueError("存在无效数值")
        return values

    matrix([key for key in reader.fieldnames if key not in ("robot_time", "frame")])
    t = matrix(["elapsed_s"]).ravel()
    if not np.all(np.diff(t) > 0):
        raise ValueError("elapsed_s 未严格递增")
    xyz = matrix(["x_mm", "y_mm", "z_mm"])
    z = xyz[:, 2]
    force = np.linalg.norm(matrix(["Fx_N", "Fy_N", "Fz_N"]), axis=1)
    spans = cycles(t, z)
    if len(spans) != 40:
        raise ValueError(
            f"检测到 {len(spans)} 段，预期 40，请检查原始记录。未写入文件。"
        )
    model = fit(
        web / "meshes/model.urdf",
        xyz,
        matrix(["qx", "qy", "qz", "qw"]),
        matrix([f"J{i}_deg" for i in range(1, 8)]),
    )
    base = source.with_name(source.stem + "_cycles")
    report = dict(
        source=source.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        rows=len(records),
        duration=t[-1] - t[0],
        model=model,
        cycles=[],
    )
    exports = {}
    for number, (a, k, b) in enumerate(spans, 1):
        name = f"cycle_{number:02d}.csv"
        exports[name] = lines[0] + "".join(lines[a + 1 : b + 2])
        peak = int(a + force[a : b + 1].argmax())
        report["cycles"].append(
            dict(
                id=number,
                file=name,
                start_line=a + 2,
                bottom_line=k + 2,
                end_line=b + 2,
                rows=b - a + 1,
                start=t[a],
                bottom=t[k],
                end=t[b],
                duration=t[b] - t[a],
                z_min=z[k],
                drop=z[a] - z[k],
                rise=z[b] - z[k],
                peak_N=force[peak],
                peak_time=t[peak],
            )
        )
    # 保留原始 28 列、数值精度和绝对/相对时间，若目标文件被修改则拒绝覆盖。
    exports["manifest.json"] = json.dumps(
        report, ensure_ascii=False, indent=2, allow_nan=False
    )
    base.mkdir(exist_ok=True)
    for name, content in exports.items():
        path = base / name
        if path.exists() and path.read_bytes() != content.encode():
            raise FileExistsError(f"目标已有不同内容：{path}")
    for name, content in exports.items():
        if not (base / name).exists():
            with (base / name).open("xb") as f:
                f.write(content.encode())
    for clip in report["cycles"]:
        clip["csv"] = exports[clip["file"]]
    # 仅发布识别出的片段。使用现有 8002 静态站点，无需硬件接口及额外服务。
    target = web / "frecord_play_data.json"
    with tempfile.NamedTemporaryFile(
        dir=web, mode="w", encoding="utf-8", delete=False
    ) as f:
        json.dump(report, f, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    os.chmod(f.name, 0o644)
    os.replace(f.name, target)
    print(
        f"{len(records)} 行，{len(spans)} 个动作，{sum(b - a + 1 for a, _, b in spans)} 行入选"
    )
    print(base, target, model, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=DEFAULT)
    parser.add_argument("--web", type=Path, default=WEB)
    args = parser.parse_args()
    analyze(args.source.resolve(), args.web.resolve())
