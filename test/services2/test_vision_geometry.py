import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'patch/service2'))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'service2'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source/service2'))
import numpy as np
from vision_geometry import VisionGeometry as G

def t(x=0,y=0,z=0,a=0):
    v=np.eye(4);v[:3,:3]=G.axis_rotation([0,1,0],a);v[:3,3]=[x,y,z];return v
x,y3,layout=t(.2,.1,.8,.3),t(.1,.05,.2,.1),t(.3,0,0,.05)
y4=np.linalg.inv(layout)@y3
samples=[]
for i in range(5):
    a=t(.1+i*.04,.2,1.2,.1+i*.04)
    samples.append({'camera_base':x,'flange':x@a@y3,'tags':{'3':{'transform':a},'4':{'transform':a@layout}}})
model=G.solve(samples)
assert np.allclose(model['targets']['3'],y3) and np.allclose(model['targets']['4'],y4)
assert np.allclose(G.predict(model,samples[3])[0],samples[3]['flange'])
for angle in [0,.1,1.2,np.pi]:
    assert np.allclose(G.transform(G.pose(t(a=angle))),t(a=angle))
print('known transforms, dual-tag prediction and quaternion roundtrip passed')
