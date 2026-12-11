"""双标签示教几何；T_A_B 将 B 系变换到 A 系，米/xyzw。无硬件调用。"""
import math
import xml.etree.ElementTree as ET
import numpy as np
from tool_geometry import ToolGeometry


class VisionGeometry:
    @staticmethod
    def matrix(value):
        t = np.asarray(value, dtype=float)
        if t.shape != (4, 4) or not np.isfinite(t).all() or not np.allclose(t[3], [0,0,0,1], atol=1e-7):
            raise ValueError('无效齐次变换')
        r = t[:3,:3]
        if not np.allclose(r.T @ r, np.eye(3), atol=1e-5) or abs(np.linalg.det(r)-1) > 1e-5:
            raise ValueError('旋转矩阵不是 SO(3)')
        return t

    @staticmethod
    def transform(pose):
        t = np.eye(4)
        t[:3,:3] = ToolGeometry.rotation(pose['orientation'])
        t[:3,3] = ToolGeometry.vector(pose['position'], 3)
        return t

    @staticmethod
    def quaternion(r):
        # 特征分解适用于包括 180 度在内的全部旋转。
        a = np.asarray(r)
        k = np.array([[a[0,0]-a[1,1]-a[2,2], a[1,0]+a[0,1], a[2,0]+a[0,2], a[2,1]-a[1,2]],
                      [a[1,0]+a[0,1], a[1,1]-a[0,0]-a[2,2], a[2,1]+a[1,2], a[0,2]-a[2,0]],
                      [a[2,0]+a[0,2], a[2,1]+a[1,2], a[2,2]-a[0,0]-a[1,1], a[1,0]-a[0,1]],
                      [a[2,1]-a[1,2], a[0,2]-a[2,0], a[1,0]-a[0,1], np.trace(a)]]) / 3
        _, vectors = np.linalg.eigh(k)
        q = vectors[:,-1]
        return (q if q[3] >= 0 else -q).tolist()

    @classmethod
    def pose(cls, value):
        t = cls.matrix(value)
        r = t[:3,:3]
        ry = math.asin(float(np.clip(-r[2,0], -1, 1)))
        if abs(math.cos(ry)) > 1e-7:
            rx, rz = math.atan2(r[2,1], r[2,2]), math.atan2(r[1,0], r[0,0])
        else:
            rx, rz = 0., math.atan2(-r[0,1], r[1,1])
        return {'position': t[:3,3].tolist(), 'orientation': cls.quaternion(r),
                'xyz_mm': (t[:3,3]*1000).tolist(), 'rxyz_deg': np.degrees([rx,ry,rz]).tolist()}

    @classmethod
    def difference(cls, a, b):
        a, b = cls.matrix(a), cls.matrix(b)
        angle = math.acos(float(np.clip((np.trace(a[:3,:3].T @ b[:3,:3])-1)/2, -1, 1)))
        return float(np.linalg.norm(a[:3,3]-b[:3,3])*1000), math.degrees(angle)

    @classmethod
    def mean(cls, transforms, mm=10., deg=4.):
        values = np.array([cls.matrix(t) for t in transforms])
        if len(values) == 0:
            raise ValueError('缺少样本')
        u, _, vt = np.linalg.svd(values[:,:3,:3].sum(axis=0))
        t = np.eye(4)
        t[:3,:3] = u @ np.diag([1,1,np.linalg.det(u @ vt)]) @ vt
        t[:3,3] = values[:,:3,3].mean(axis=0)
        errors = [cls.difference(t, v) for v in values]
        if max(e[0] for e in errors) > mm or max(e[1] for e in errors) > deg:
            raise ValueError('样本不一致：最大偏差 %.2f mm / %.2f°，请停稳、确认同一目标后重采' % tuple(np.max(errors, axis=0)))
        return t, {'max_mm': float(np.max(errors,axis=0)[0]), 'max_deg': float(np.max(errors,axis=0)[1]),
                   'rms_mm': float(np.sqrt(np.mean(np.array(errors)[:,0]**2)))}

    @classmethod
    def solve(cls, samples):
        if len(samples) != 5:
            raise ValueError('必须完成五次独立采样')
        observed = [cls.matrix(s['camera_base']) @ cls.matrix(s['tags']['3']['transform']) for s in samples]
        if max(cls.difference(observed[0], t)[0] for t in observed) < 20:
            raise ValueError('五次观测位置变化不足 20 mm，请改变底盘位置并重新示教到同一目标')
        targets, errors = {}, {}
        for tag in ('3','4'):
            ys = [np.linalg.inv(cls.matrix(s['camera_base']) @ cls.matrix(s['tags'][tag]['transform'])) @ cls.matrix(s['flange']) for s in samples]
            y, error = cls.mean(ys, mm=15., deg=5.)
            targets[tag], errors[tag] = y.tolist(), error
        layouts = [np.linalg.inv(cls.matrix(s['tags']['3']['transform'])) @ cls.matrix(s['tags']['4']['transform']) for s in samples]
        layout, error = cls.mean(layouts, mm=15., deg=5.)
        return {'targets': targets, 'errors': errors, 'layout': layout.tolist(), 'layout_error': error,
                'calibration_tolerance': {'max_mm': 15., 'max_deg': 5.}}

    @classmethod
    def predict(cls, model, observation):
        tags = observation['tags']
        layout = np.linalg.inv(cls.matrix(tags['3']['transform'])) @ cls.matrix(tags['4']['transform'])
        mm, deg = cls.difference(layout, model['layout'])
        if mm > 22 or deg > 6:
            raise ValueError('两标签相对布局偏差 %.2f mm / %.2f°（容差 22 mm / 6°），请检查固定位置或识别稳定性' % (mm, deg))
        predictions = [cls.matrix(observation['camera_base']) @ cls.matrix(tags[k]['transform']) @ cls.matrix(model['targets'][k]) for k in ('3','4')]
        mm, deg = cls.difference(*predictions)
        if mm > 22 or deg > 6:
            raise ValueError('两码预测不一致：%.2f mm / %.2f°（容差 22 mm / 6°）' % (mm,deg))
        target, _ = cls.mean(predictions, mm=11., deg=4.)
        return target, {'pair_mm': mm, 'pair_deg': deg}

    @staticmethod
    def axis_rotation(axis, angle):
        axis = np.asarray(axis, dtype=float)
        axis /= np.linalg.norm(axis)
        x,y,z = axis
        k = np.array([[0,-z,y],[z,0,-x],[-y,x,0]])
        return np.eye(3)+math.sin(angle)*k+(1-math.cos(angle))*(k@k)

    @classmethod
    def forward(cls, urdf, angles, target):
        joints = {j.find('child').get('link'): j for j in ET.parse(urdf).getroot().findall('joint')}
        chain, link = [], target
        while link != 'base_link':
            if link not in joints or len(chain) > 64:
                raise ValueError('URDF 坐标链缺失: '+link)
            j = joints[link]; chain.append(j); link = j.find('parent').get('link')
        result = np.eye(4)
        for j in reversed(chain):
            origin, t = j.find('origin'), np.eye(4)
            xyz = [float(x) for x in origin.get('xyz','0 0 0').split()] if origin is not None else [0,0,0]
            rpy = [float(x) for x in origin.get('rpy','0 0 0').split()] if origin is not None else [0,0,0]
            t[:3,3] = xyz
            t[:3,:3] = cls.axis_rotation([0,0,1],rpy[2]) @ cls.axis_rotation([0,1,0],rpy[1]) @ cls.axis_rotation([1,0,0],rpy[0])
            if j.get('type') != 'fixed':
                name = j.get('name')
                if name not in angles or not math.isfinite(angles[name]):
                    raise ValueError('缺失关节状态: '+name)
                motion = np.eye(4)
                axis = [float(x) for x in j.find('axis').get('xyz').split()]
                if j.get('type') in ('revolute','continuous'):
                    motion[:3,:3] = cls.axis_rotation(axis,angles[name])
                elif j.get('type') == 'prismatic':
                    motion[:3,3] = np.array(axis)*angles[name]
                else:
                    raise ValueError('不支持的关节类型')
                t = t @ motion
            result = result @ t
        return result
