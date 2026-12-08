"""专用视觉环境子进程；只读指定原图，输出真实内参下的双标签位姿。"""
import base64
import json
import sys
from pathlib import Path
import cv2
import numpy as np
from pyapriltags import Detector
from vision_geometry import VisionGeometry


class VisionDetector:
    @staticmethod
    def detect(filename, parameter_dir='/data/parameters/sensor'):
        color = cv2.imread(str(filename), cv2.IMREAD_COLOR)
        image = None if color is None else cv2.cvtColor(color, cv2.COLOR_BGR2GRAY)
        if image is None:
            raise ValueError('原始照片不可读取')
        h,w = image.shape
        if (w,h) not in ((640,400),(1280,800)):
            raise ValueError('相机分辨率与标定文件不匹配: %s' % ((w,h),))
        name = 'intrinsic_head_front_rgb' + ('_high' if w == 1280 else '') + '.json'
        params = json.loads((Path(parameter_dir)/name).read_text())
        k = np.array([[params['Fx'],0,params['Cx']],[0,params['Fy'],params['Cy']],[0,0,1]],dtype=float)
        d = np.array([params[x] for x in ('k1','k2','p1','p2','k3')],dtype=float)
        detections = Detector(families='tag36h11',nthreads=2,quad_decimate=1.,refine_edges=1).detect(image)
        scale = 1
        if not {3,4}.issubset({int(t.tag_id) for t in detections}):
            scale = 2
            detections = Detector(families='tag36h11',nthreads=2,quad_decimate=1.,refine_edges=1).detect(
                cv2.resize(image,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC))
        found = [int(t.tag_id) for t in detections]
        if found.count(3) != 1 or found.count(4) != 1:
            raise ValueError('需要同时看清 ID 3 和 ID 4；本次识别到 %s' % found)
        s = .097/2
        points = np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]],dtype=float)
        tags = {}
        for detection in detections:
            if detection.tag_id not in (3,4):
                continue
            corners = (np.asarray(detection.corners,dtype=float)+.5)/scale-.5
            if detection.hamming != 0 or detection.decision_margin < 20:
                raise ValueError('标签解码质量不足')
            if min(np.linalg.norm(corners-np.roll(corners,1,axis=0),axis=1)) < 24:
                raise ValueError('标签过小，请靠近后拍摄')
            solved = cv2.solvePnPGeneric(points,corners,k,d,flags=cv2.SOLVEPNP_IPPE_SQUARE)
            candidates = []
            for rv,tv in zip(solved[1],solved[2]):
                r,_ = cv2.Rodrigues(rv)
                if np.min((r@points.T+tv)[2]) <= .05:
                    continue
                projected,_ = cv2.projectPoints(points,rv,tv,k,d)
                error = float(np.sqrt(np.mean(np.sum((projected.reshape(-1,2)-corners)**2,axis=1))))
                t = np.eye(4); t[:3,:3]=r; t[:3,3]=tv.ravel()
                candidates.append((error,t))
            candidates.sort(key=lambda x:x[0])
            if not candidates or candidates[0][0] > 1.5:
                raise ValueError('标签重投影误差过大或深度无效')
            if len(candidates)>1:
                relative = candidates[0][1][:3,:3].T @ candidates[1][1][:3,:3]
                angle = np.degrees(np.arccos(np.clip((np.trace(relative)-1)/2,-1,1)))
                if angle > 15 and candidates[1][0]-candidates[0][0] < .15:
                    raise ValueError('平面标签姿态存在歧义，请稍微改变拍摄角度')
            error,t = candidates[0]
            pose = VisionGeometry.pose(t)
            # 原图坐标；绘制标签局部正 X/Y/Z，轴长为黑框边长的一半。
            rv,_ = cv2.Rodrigues(t[:3,:3])
            axis_points = np.array([[0,0,0],[s,0,0],[0,s,0],[0,0,s]],dtype=float)
            axes,_ = cv2.projectPoints(axis_points,rv,t[:3,3],k,d)
            tags[str(detection.tag_id)] = {'transform':t.tolist(),'center':((detection.center+.5)/scale-.5).tolist(),
                'corners':corners.tolist(),'depth_m':float(t[2,3]),'reprojection_px':error,
                'decision_margin':float(detection.decision_margin),'size_m':.097,
                'xyz_mm':pose['xyz_mm'],'rxyz_deg':pose['rxyz_deg'],
                'axes_pixels':axes.reshape(-1,2).tolist(),'axis_length_m':s}
        ok, encoded = cv2.imencode('.jpg',color,[int(cv2.IMWRITE_JPEG_QUALITY),90])
        if not ok:
            raise ValueError('采样 RGB 图编码失败')
        return {'rgb_image':base64.b64encode(encoded).decode('ascii'),'tags':tags,'intrinsics':params,'intrinsics_file':name,'resolution':[w,h],'detection_scale':scale,
                'depth_source':'AprilTag PnP 光轴深度（非深度传感器）'}


if __name__ == '__main__':
    try:
        print(json.dumps({'success':True,**VisionDetector.detect(sys.argv[1])}))
    except Exception as error:
        print(json.dumps({'success':False,'error':str(error)},ensure_ascii=False))
        sys.exit(1)
