exec(open(__file__.replace('test_vision_session.py','test_vision_geometry.py')).read())
from vision_calibration_controller import VisionCalibrationController as C
import tempfile
with tempfile.TemporaryDirectory() as folder:
    c=C(None,None,None,folder,folder,lambda:False)
    c._snapshot=lambda side:{'fixed_joints':{'head':.1}}
    c._fingerprint=lambda:{'fixture':'1'};c._observe=lambda side,fixed:{'fixture':True}
    sid=c.start('right')['session']
    assert c.sample(sid,'right',0)['sample']['fixture']
    for call in [lambda:c.sample(sid,'left',0),lambda:c.sample(sid,'right',5),lambda:c.save(sid,'right','incomplete'),lambda:c._fixed({'head':.1},{'head':.2})]:
        try:call();raise AssertionError('invalid sample/session accepted')
        except ValueError:pass
    c.dispatch({'cmd':'start','side':'right','time':'unique'})
    try:c.dispatch({'cmd':'start','side':'right','time':'unique'});raise AssertionError('duplicate accepted')
    except ValueError:pass
print('session side, index, incomplete save, fixed joints and request dedup passed')
