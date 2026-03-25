"""Shared protocol and screw-tip kinematics. No robot API calls."""

import hashlib
import json
import math
import ssl
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parent
PROFILE = json.loads((ROOT / "profile.json").read_text())
IDENTITY = hashlib.sha256((ROOT / "profile.json").read_bytes()).hexdigest()
KEYS = Path.home() / ".config/g2-ppo"
PORT = 18761
Q = Rotation.from_matrix(PROFILE["flange_from_tcp_rotation"])
D = np.asarray(PROFILE["offset_mm"])
NUT = np.asarray(PROFILE["nut_mm"])
REF = Rotation.from_quat([-0.85484135, 0.51579631, -0.01699677, -0.05395864])
R = PROFILE["reward7"]
FIELDS = [
    "tcp_Fx_N",
    "tcp_Fy_N",
    "tcp_Fz_N",
    "tcp_Mx_Nm",
    "tcp_My_Nm",
    "tcp_Mz_Nm",
    "tcp_z_mm",
]
if (
    PROFILE["observations"] != FIELDS
    or R["columns"] != FIELDS[:3] + FIELDS[-1:] + FIELDS[3:6]
):
    raise ValueError("profile order")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def vector(a, n):
    require(
        isinstance(a, list)
        and len(a) == n
        and all(type(v) in (int, float) and math.isfinite(v) for v in a),
        "invalid vector",
    )
    return np.asarray(a, dtype=float)


def rotation(q):
    v = vector(q, 4)
    require(abs(np.linalg.norm(v) - 1) < 0.001, "quaternion norm")
    return Rotation.from_quat(v)


def tip(raw):
    rf = rotation(raw["q_xyzw"])
    w = vector(raw["wrench"], 6)
    rt = rf * Q
    return dict(
        xyz_mm=(vector(raw["xyz_mm"], 3) + rf.apply(D)).tolist(),
        q_xyzw=rt.as_quat().tolist(),
        rpy_deg=rt.as_euler("xyz", degrees=True).tolist(),
        wrench=np.r_[
            Q.inv().apply(w[:3]), Q.inv().apply(w[3:] - np.cross(D / 1000, w[:3]))
        ].tolist(),
    )


def flange_target(tcp, delta):
    rt = Rotation.from_euler("xyz", delta[3:], degrees=True) * rotation(tcp["q_xyzw"])
    rf = rt * Q.inv()
    p = vector(tcp["xyz_mm"], 3) + delta[:3] - rf.apply(D)
    return p / 1000, rf.as_quat()


def observed(tcp):
    return tcp["wrench"] + [tcp["xyz_mm"][2]]


def limits(z):
    a = min(1.0, max(0.0, (z - 778) / 20))
    return (1 - a) * np.array(PROFILE["near"]) + a * np.array(PROFILE["far"])


def score(tcp, ref):
    fx, fy, fz, mx, my, mz, z = observed(tcp)
    v = np.array([fx, fy, fz, z, mx, my, mz])
    err = (v - R["target"]) / R["scale"]
    return min(1.0, max(0.0, (ref - fz) / R["ramp_N"])) * math.exp(
        -0.5 * np.dot(R["weight"], err**2)
    )


def check_reply(reply, seq, z):
    require(
        reply["id"] == seq
        and reply["profile"] == IDENTITY
        and reply["model"] == PROFILE["sha256"],
        "unexpected reply",
    )
    a = vector(reply["delta"], 6)
    require((abs(a) <= limits(z) + 1e-5).all(), "model limit")
    return a


def context(server=False):
    purpose = ssl.Purpose.CLIENT_AUTH if server else ssl.Purpose.SERVER_AUTH
    ctx = ssl.create_default_context(purpose, cafile=str(KEYS / "ca.crt"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_cert_chain(KEYS / "node.crt", KEYS / "node.key")
    return ctx


def encode(data):
    return (json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n").encode()


def read_line(stream):
    b = stream.readline(8193)
    if not b:
        raise EOFError
    require(len(b) <= 8192 and b.endswith(b"\n"), "bad message length")
    return json.loads(b)
