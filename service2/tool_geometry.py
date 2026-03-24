"""TCP 四姿态同点标定和刚体变换；米、xyzw，不访问机器人。"""
import numpy as np


class ToolGeometry:
    @staticmethod
    def vector(value, size):
        result = np.asarray(value, dtype=float)
        if result.shape != (size,) or not np.isfinite(result).all():
            raise ValueError("坐标必须是有限数值向量")
        return result

    @classmethod
    def rotation(cls, quaternion):
        q = cls.vector(quaternion, 4)
        if abs(np.linalg.norm(q) - 1) > 0.01:
            raise ValueError("四元数必须归一化，顺序为 xyzw")
        x, y, z, w = q / np.linalg.norm(q)
        return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                         [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                         [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])

    @classmethod
    def solve(cls, samples):
        if not isinstance(samples, list) or len(samples) != 4:
            raise ValueError("必须捕捉四个不同姿态，尖端始终接触同一固定点")
        positions = np.array([cls.vector(s['position'], 3) for s in samples])
        rotations = np.array([cls.rotation(s['orientation']) for s in samples])
        matrix = (rotations - rotations.mean(axis=0)).reshape(-1, 3)
        tip, _, rank, singular = np.linalg.lstsq(
            matrix, (positions.mean(axis=0)-positions).ravel(), rcond=None)
        if rank != 3 or singular[-1] < 0.05:
            raise ValueError("姿态变化不足：请至少绕两个不同方向倾转后重新捕捉")
        contacts = positions + rotations @ tip
        rms = float(np.sqrt(np.mean(np.sum((contacts-contacts.mean(axis=0))**2, axis=1))))
        if rms > 0.003:
            raise ValueError(f"标定误差 {rms*1000:.2f} mm 超过 3 mm，请重新采样")
        if np.linalg.norm(tip) > 0.5:
            raise ValueError("工具偏移超过 0.5 m，请检查单位和采样")
        return dict(zip(('x', 'y', 'z', 'rx', 'ry', 'rz'), [*tip.tolist(), 0., 0., 0.])) | {'rms_mm': rms*1000}

    @classmethod
    def tcp_pose(cls, flange, value):
        tip = cls.vector([value[k] for k in ('x', 'y', 'z')], 3)
        position = cls.vector(flange['position'], 3) + cls.rotation(flange['orientation']) @ tip
        return {'position': position.tolist(), 'orientation': list(flange['orientation'])}

    @classmethod
    def flange_pose(cls, tcp, value):
        tip = cls.vector([value[k] for k in ('x', 'y', 'z')], 3)
        position = cls.vector(tcp['position'], 3) - cls.rotation(tcp['orientation']) @ tip
        return {'position': position.tolist(), 'orientation': list(tcp['orientation'])}
