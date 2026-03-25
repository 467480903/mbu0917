#!/usr/bin/env python3
"""G2 右手螺丝批离线同点标定与轨迹转换。只读日志，不连接 GDK。"""

import argparse
import csv
import hashlib
import io
import json
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

STEM = "right_arm_20260324_234044_175779"
DEFAULT = Path("/data/g2_traditional/frecord") / (STEM + "_cycles")
POSE = ["x_mm", "y_mm", "z_mm", "rx_deg", "ry_deg", "rz_deg", "qx", "qy", "qz", "qw"]
FRAME = "screwdriver_tip"
HUBER_MM = 2.0
WRENCH = ["Fx_N", "Fy_N", "Fz_N", "Mx_Nm", "My_Nm", "Mz_Nm"]
# 列为 TCP 的 X、Y、Z 轴在法兰系中的方向，Z 沿原页面的绿色 +Y。
FLANGE_FROM_TCP = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])


def tip_wrench(wrench, offset_mm):
    """输入按法兰系、关于法兰原点解释，输出关于批头、沿 TCP 轴。"""
    if not np.isfinite(wrench).all():
        raise ValueError("输入六维力包含无效数值")
    force = wrench[:, :3]
    moment = wrench[:, 3:] - np.cross(np.asarray(offset_mm) / 1000, force)
    return np.column_stack((force @ FLANGE_FROM_TCP, moment @ FLANGE_FROM_TCP))


def tip_angles(rotations):
    """基座系中的 TCP 朝向，欧拉角满足 Rz Ry Rx，四元数为 xyzw。"""
    tip = Rotation.from_matrix(rotations @ FLANGE_FROM_TCP)
    return np.column_stack((tip.as_euler("xyz", degrees=True), tip.as_quat()))


def load(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    raw = (folder.parent / manifest["source"]).read_bytes()
    if (
        hashlib.sha256(raw).hexdigest() != manifest["sha256"]
        or len(manifest["cycles"]) != 40
    ):
        raise ValueError("源文件哈希或分段数量有误")
    source = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    records = []
    previous = 1
    for i, c in enumerate(manifest["cycles"], 1):
        lines = list(csv.reader((folder / c["file"]).open(encoding="utf-8-sig")))
        a, b = c["start_line"], c["end_line"]
        if (
            c["id"] != i
            or previous >= a
            or lines != [source[0]] + source[a - 1 : b]
            or len(lines) != c["rows"] + 1
        ):
            raise ValueError(f"第 {i} 段与源数据不一致")
        previous = b
        header, *rows = lines
        if any(
            row[header.index("frame")] != "arm_r_end_link"
            or float(row[header.index("error_code")]) != 0
            for row in rows
        ):
            raise ValueError(f"第 {i} 段存在异常状态")
        values = np.array(
            [
                [float(row[header.index(k)]) for k in POSE + ["Fy_N", "elapsed_s"]]
                for row in rows
            ]
        )
        q = values[:, 6:10]
        if (
            not np.isfinite(values).all()
            or np.any(np.diff(values[:, -1]) <= 0)
            or np.max(abs(np.linalg.norm(q, axis=1) - 1)) > 0.001
        ):
            raise ValueError(f"第 {i} 段存在无效位姿或时间")
        records.append(
            (values[:, :3], Rotation.from_quat(q).as_matrix(), values[:, 10], rows)
        )
    return manifest, source[0], records


def contacts(records, band=2.0, delta=1.5):
    positions, rotations, masks = [], [], []
    for i, (p, r, fy, _) in enumerate(records, 1):
        height = p[:, 2] - p[:, 2].min()
        high = fy[height > 20]
        if not len(high):
            raise ValueError(f"第 {i} 段无法估计力基线")
        mask = (height <= band) & (fy <= np.median(high) - delta)
        if not mask.any():
            raise ValueError(f"第 {i} 段无满足条件的接触帧")
        positions.append(p[mask].mean(axis=0))
        # 平均后的变换点为 mean(p) + mean(R) @ d，无需将 mean(R) 投影回 SO(3)。
        rotations.append(r[mask].mean(axis=0))
        masks.append(mask)
    return np.array(positions), np.array(rotations), masks


def solve(p, r):
    """以段为单位做 Huber 加权，联立求解法兰局部偏移 d 和基座固定点 C。"""
    A = np.concatenate((r, -np.broadcast_to(np.eye(3), r.shape)), axis=2)
    w = np.ones(len(p))
    for _ in range(100):
        s = np.sqrt(w)
        x, _, rank, _ = np.linalg.lstsq(
            (A * s[:, None, None]).reshape(-1, 6), (-p * s[:, None]).ravel(), rcond=None
        )
        if rank != 6:
            raise ValueError("姿态分布不足以解算三轴偏移")
        e = np.linalg.norm(p + A @ x, axis=1)
        nw = np.minimum(1, HUBER_MM / np.maximum(e, 1e-12))
        if abs(nw - w).max() < 1e-9:
            return x[:3], x[3:], e
        w = nw
    raise ValueError("迭代未收敛")


def rms(e):
    return float(np.sqrt(np.mean(np.square(e))))


def calibrate(records):
    p, r, masks = contacts(records)
    d, nut, errors = solve(p, r)
    singular = np.linalg.svd((r - r.mean(0)).reshape(-1, 3), compute_uv=False)
    if singular[-1] < 0.05 or np.linalg.norm(d) > 500 or rms(errors) > 3:
        raise ValueError("姿态跨度、偏移或残差不满足工程检查条件")
    loo = []
    for i in range(len(p)):
        keep = np.arange(len(p)) != i
        di, ci, _ = solve(p[keep], r[keep])
        loo.append(float(np.linalg.norm(p[i] + r[i] @ di - ci)))
    rng = np.random.default_rng(42)
    offsets = []
    for _ in range(500):
        idx = rng.integers(len(p), size=len(p))
        offsets.append(solve(p[idx], r[idx])[0])
    sensitivity = {}
    for band in [1, 3]:
        pp, rr, _ = contacts(records, band)
        sensitivity[str(band)] = solve(pp, rr)[0].tolist()
    metrics = {
        "rms_mm": rms(errors),
        "max_mm": float(max(errors)),
        "loo_rms_mm": rms(loo),
        "loo_max_mm": max(loo),
        "singular_values": singular.tolist(),
        "bootstrap_500_p025_p975_mm": np.percentile(
            offsets, [2.5, 97.5], axis=0
        ).tolist(),
        "alternative_z_band_mm_to_offset_mm": sensitivity,
    }
    return d, nut, masks, errors, loo, metrics


def convert(folder):
    manifest, header, records = load(folder)
    d, nut, masks, errors, loo, metrics = calibrate(records)
    value = dict(
        zip(("x", "y", "z", "rx", "ry", "rz"), [*list(d / 1000), -np.pi / 2, 0.0, 0.0]),
        rms_mm=metrics["rms_mm"],
    )
    meta = {
        "source": manifest["source"],
        "sha256": manifest["sha256"],
        "frame": FRAME,
        "parent": "arm_r_end_link",
        "offset_mm": d.tolist(),
        "nut_mm": nut.tolist(),
        "value": value,
        "value_units": "m, rad",
        "schema_version": 2,
        "orientation": "TCP (+X,+Y,+Z) = flange (+X,-Z,+Y). Selected by convention, not measured.",
        "flange_from_tcp_rotation": FLANGE_FROM_TCP.tolist(),
        "wrench": {
            "input_assumption": "GDK wrench expressed in arm_r_end_link axes about its origin. Not independently confirmed.",
            "output": "TCP axes about screwdriver_tip. No zeroing or additional gravity compensation.",
            "columns": ["tcp_" + k for k in WRENCH],
            "formula": "F_tcp = Q.T @ F, M_tcp = Q.T @ (M - cross(offset_mm/1000, F)), Q = flange_from_tcp_rotation",
        },
        "method": "Mean p and R per cycle for flange Z <= min+2 mm and Fy <= median(Fy at Z > min+20 mm)-1.5 N. Huber 2 mm per cycle.",
        "note": "Offline only. TCP pose in base, TCP wrench in tool frame. Unprefixed data unchanged.",
        "metrics": metrics,
        "cycles": [],
    }
    files = {}
    distances = []
    for i, (c, (p, r, _, rows), mask) in enumerate(
        zip(manifest["cycles"], records, masks)
    ):
        xyz = p + r @ d
        angles = tip_angles(r)
        wrench = np.array(
            [[float(row[header.index(k)]) for k in WRENCH] for row in rows]
        )
        transformed = tip_wrench(wrench, d)
        dist = np.linalg.norm(xyz - nut, axis=1)
        distances.extend(dist[mask])
        name = f"tcp_{i + 1:02}.csv"
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(
            header
            + ["tcp_frame"]
            + ["tcp_" + k for k in POSE]
            + ["contact_candidate", "distance_to_nut_mm"]
            + ["tcp_" + k for k in WRENCH]
        )
        for row, point, contact, length, pose, force_torque in zip(
            rows, xyz, mask, dist, angles, transformed
        ):
            writer.writerow(
                row
                + [FRAME]
                + [f"{v:.9f}" for v in point]
                + [f"{v:.14g}" for v in pose]
                + [int(contact), f"{length:.9f}"]
                + [f"{v:.14g}" for v in force_torque]
            )
        files[name] = out.getvalue()
        meta["cycles"].append(
            {
                "id": i + 1,
                "file": name,
                "source_file": c["file"],
                "rows": len(rows),
                "contact_frames": int(mask.sum()),
                "mean_tip_mm": xyz[mask].mean(axis=0).tolist(),
                "residual_mm": float(errors[i]),
                "loo_mm": loo[i],
            }
        )
    metrics.update(
        contact_frames=len(distances),
        frame_rms_mm=rms(distances),
        rows=sum(c["rows"] for c in meta["cycles"]),
    )
    return meta, files


def publish(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content.encode() if isinstance(content, str) else content)
        tmp = Path(f.name)
    tmp.chmod(0o644)
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--web-dir", type=Path, help="另外发布回放用 JSON")
    args = parser.parse_args()
    dest = args.output_dir or args.input_dir.with_name(
        args.input_dir.name.removesuffix("_cycles") + "_tcp"
    )
    meta, files = convert(args.input_dir)
    report = json.dumps(meta, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    contents = {**files, "calibration.json": report}
    if dest.exists():
        if {p.name for p in dest.iterdir()} != set(contents) or any(
            (dest / name).read_bytes() != v.encode() for name, v in contents.items()
        ):
            raise FileExistsError(f"{dest} 已存在且内容不同，请指定新的 --output-dir")
    else:
        with tempfile.TemporaryDirectory(dir=dest.parent) as stage:
            for name, v in contents.items():
                (Path(stage) / name).write_bytes(v.encode())
            Path(stage).chmod(0o755)
            Path(stage).rename(dest)
    if args.web_dir:
        publish(
            args.web_dir / "frecord_tcp_data.json",
            json.dumps({"calibration": meta, "files": files}, allow_nan=False),
        )
        publish(args.web_dir / "frecord_tcp.json", report)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in contents.items():
                archive.writestr(dest.name + "/" + name, content)
        publish(args.web_dir / "frecord_tcp_40.zip", buf.getvalue())
    print(dest)
    print(
        json.dumps({k: meta[k] for k in ["offset_mm", "nut_mm", "metrics"]}, indent=2)
    )


if __name__ == "__main__":
    main()
