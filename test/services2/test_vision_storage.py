exec(open(__file__.replace('test_vision_storage.py','test_vision_geometry.py')).read())
import tempfile,time
from vision_calibration_controller import VisionCalibrationController as C
with tempfile.TemporaryDirectory() as folder:
    c=C(None,None,None,folder,folder,lambda:False);c._fingerprint=lambda:{'fixture':'1'}
    c.sessions['s']={'side':'right','clock':time.monotonic(),'samples':[{**s,'camera_base':s['camera_base'].tolist(),'flange':s['flange'].tolist(),'tags':{k:{'transform':v['transform'].tolist()} for k,v in s['tags'].items()}} for s in samples], 'fixed':{},'fingerprint':{'fixture':'1'}}
    assert c.save('s','right','离线测试')['name']=='离线测试'
    assert len(c.list_files()['items'])==1
    assert c._load('离线测试','right')['schema']==1
    try:c.save('s','right','离线测试');raise AssertionError('overwrite')
    except ValueError:pass
    for name,side in [('../escape','right'),('离线测试','left')]:
        try:c._load(name,side);raise AssertionError('invalid accepted')
        except ValueError:pass
    c._fingerprint=lambda:{'fixture':'changed'}
    try:c._load('离线测试','right');raise AssertionError('changed parameters accepted')
    except ValueError:pass
print('atomic storage, no overwrite, name/side/parameter checks passed')
