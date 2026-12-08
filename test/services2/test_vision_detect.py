"""在机器人专用环境运行；合成角点验证 97mm 和畸变 PnP。"""
import sys,json,tempfile,base64
from pathlib import Path
sys.path.insert(0,'/data/mbu0917/service2')
import cv2,numpy as np,vision_detect as module
from types import SimpleNamespace
s=.097/2;points=np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]])
params=dict(Fx=400,Fy=400,Cx=320,Cy=200,k1=.01,k2=-.01,p1=0,p2=0,k3=0)
k=np.array([[400.,0,320],[0,400,200],[0,0,1]]);d=np.array([.01,-.01,0,0,0.])
rv=np.array([.4,.1,.05]);tv=np.array([.03,.01,.7]);corners=cv2.projectPoints(points,rv,tv,k,d)[0].reshape(4,2)
original=module.Detector;module.Detector=lambda **kw:SimpleNamespace(detect=lambda im:[SimpleNamespace(tag_id=i,corners=corners,center=corners.mean(0),hamming=0,decision_margin=40) for i in (3,4)])
with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);(root/'intrinsic_head_front_rgb.json').write_text(json.dumps(params));cv2.imwrite(str(root/'test.png'),np.zeros((400,640),np.uint8))
    result=module.VisionDetector.detect(root/'test.png',root)
    assert np.allclose(np.array(result['tags']['3']['transform'])[:3,3],tv,atol=1e-6)
    assert cv2.imdecode(np.frombuffer(base64.b64decode(result['rgb_image']),np.uint8),1).shape==(400,640,3)
    expected=cv2.projectPoints(np.array([[0.,0,0],[s,0,0],[0,s,0],[0,0,s]]),rv,tv,k,d)[0].reshape(4,2)
    assert np.allclose(result['tags']['3']['axes_pixels'],expected,atol=1e-5)
module.Detector=original
print('97mm object scale, original-pixel corners and distortion PnP passed')
