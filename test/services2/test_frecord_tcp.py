"""只读校验离线轨迹及网页数据，不启动服务、不导入 GDK。"""

import sys
import json
import csv
import hashlib
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
import zipfile

base = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(base / "service2"))
from tool_geometry import ToolGeometry

root = Path("/data/g2_traditional/frecord")
stem = "right_arm_20260324_234044_175779"
output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / (stem + "_tcp")
web_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else base / "web"
metadata = json.loads((output / "calibration.json").read_bytes())
assert metadata["schema_version"] == 2
Q = np.array(metadata["flange_from_tcp_rotation"])
assert np.allclose(Q, Rotation.from_euler("x", -90, degrees=True).as_matrix())
assert np.allclose(
    Q,
    Rotation.from_euler(
        "xyz", [metadata["value"][k] for k in ("rx", "ry", "rz")]
    ).as_matrix(),
)
assert (
    hashlib.sha256((root / metadata["source"]).read_bytes()).hexdigest()
    == metadata["sha256"]
)
web = json.loads((web_dir / "frecord_tcp_data.json").read_bytes())
archive = zipfile.ZipFile(web_dir / "frecord_tcp_40.zip")
assert len(archive.namelist()) == 41 and archive.testzip() is None
assert (
    archive.read(output.name + "/calibration.json")
    == (output / "calibration.json").read_bytes()
)
assert (
    metadata
    == web["calibration"]
    == json.loads((web_dir / "frecord_tcp.json").read_bytes())
)
assert (
    len(list(output.glob("*.csv")))
    == len(metadata["cycles"])
    == len(web["files"])
    == 40
)
n = 0
distances = []
for clip in metadata["cycles"]:
    file = output / clip["file"]
    assert file.read_bytes() == web["files"][file.name].encode()
    assert file.read_bytes() == archive.read(output.name + "/" + file.name)
    original = list(
        csv.DictReader((root / (stem + "_cycles") / clip["source_file"]).open())
    )
    modified = list(csv.DictReader(file.open()))
    assert len(original) == len(modified) == clip["rows"]
    contact = []
    for old, new in zip(original, modified):
        assert old.items() <= new.items() and new["tcp_frame"] == metadata["frame"]
        flange = dict(
            position=[float(old[a + "_mm"]) / 1000 for a in "xyz"],
            orientation=[float(old["q" + a]) for a in "xyzw"],
        )
        tcp = ToolGeometry.tcp_pose(flange, metadata["value"])
        xyz = np.array([float(new["tcp_" + a + "_mm"]) for a in "xyz"])
        R = ToolGeometry.rotation(flange["orientation"])
        T = ToolGeometry.rotation([float(new["tcp_q" + a]) for a in "xyzw"])
        assert np.max(abs(T - R @ Q)) < 1e-10 and np.max(abs(T[:, 2] - R[:, 1])) < 1e-10
        euler = Rotation.from_euler(
            "xyz", [float(new["tcp_r" + a + "_deg"]) for a in "xyz"], degrees=True
        )
        assert np.max(abs(euler.as_matrix() - T)) < 1e-10

        def vector(prefix, unit):
            return np.array([float(new[prefix + a + unit]) for a in "xyz"])

        f0, m0 = R @ vector("F", "_N"), R @ vector("M", "_Nm")
        f1, m1 = T @ vector("tcp_F", "_N"), T @ vector("tcp_M", "_Nm")
        # 基座原点的合力矩应保持不变，独立检查力臂方向及毫米与米的换算。
        assert np.linalg.norm(f0 - f1) < 1e-9
        assert (
            np.linalg.norm(
                m0 + np.cross(flange["position"], f0) - m1 - np.cross(xyz / 1000, f1)
            )
            < 1e-9
        )
        assert np.linalg.norm(xyz - 1000 * np.array(tcp["position"])) < 1e-7
        tcp["position"] = xyz / 1000
        back = ToolGeometry.flange_pose(tcp, metadata["value"])
        assert np.linalg.norm(np.subtract(back["position"], flange["position"])) < 1e-10
        assert (
            abs(
                np.linalg.norm(xyz - metadata["nut_mm"])
                - float(new["distance_to_nut_mm"])
            )
            < 1e-7
        )
        if new["contact_candidate"] == "1":
            contact.append(xyz)
        n += 1
    assert len(contact) == clip["contact_frames"]
    distances.append(np.linalg.norm(np.mean(contact, axis=0) - metadata["nut_mm"]))
    assert abs(distances[-1] - clip["residual_mm"]) < 1e-7
assert n == metadata["metrics"]["rows"] == 4138
assert abs(np.mean(np.square(distances)) ** 0.5 - metadata["metrics"]["rms_mm"]) < 1e-7
print(
    "PASS: 40 files,",
    n,
    "rows, pose, Z axis, force, moment about base, source columns, contact residuals, web ZIP",
)
