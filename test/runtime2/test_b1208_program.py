"""假机器人验证取料→转运→放料→二次取料；不连接 MQTT。"""
import runpy,sys,types,unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
PROGRAM=ROOT/'1208/programs/sl_pick_b1208.py'
if not PROGRAM.exists():PROGRAM=Path('/data/g2_traditional/program/sl_pick_b1208.py')
SCHEMES=['SL12081819','WQXL12082002','WQ12082002']
TARGETS={name:{'position':pos,'orientation':[0,0,0,1],'side':'right','frame':'base_link','controlled_point':'flange'} for name,pos in zip(SCHEMES,[[.45,-.37,.89],[.55,-.2,.8],[.6,-.3,.9]])}
class Robot:
    calls=[];fail_at=None
    def __init__(self,**kw):pass
    def __getattr__(self,name):
        def call(*args,**kw):
            self.calls.append((name,deepcopy(args),deepcopy(kw)))
            if len(self.calls)==self.fail_at:raise RuntimeError('操作失败')
            if name=='二维码纠正':return deepcopy(TARGETS[kw['方案']])
            return True
        return call
class Tests(unittest.TestCase):
    def run_program(self,fail_at=None):
        Robot.calls=[];Robot.fail_at=fail_at
        fake=types.ModuleType('runtime2');fake.G2=Robot
        with patch.dict(sys.modules,{'runtime2':fake}):return runpy.run_path(str(PROGRAM))
    def test_sequence_and_targets(self):
        state=self.run_program()
        simplified=[]
        for name,args,kw in Robot.calls:
            simplified.append((name,args[0] if name in ['全身关节运动','底盘地图点运动'] else kw['方案'] if name=='二维码纠正' else kw['右夹爪'] if name=='夹爪' else None))
        J='全身关节运动'; B='底盘地图点运动'; Q='二维码纠正'; G='夹爪'; P='右手坐标姿态运动'
        expected=[(J,'W_SL_1'),(B,'1'),(Q,SCHEMES[0]),(G,1.),(J,'W_SL_2'),(P,None),(P,None),(P,None),(G,0.),(P,None),
            (J,'W_SL_3'),(J,'W_SL_4'),(J,'W_WQ_SL_1'),(B,'4'),(J,'W_WQ_SL_2'),(J,'W_WQ_SL_3'),(J,'W_WQ_SL_4'),(Q,SCHEMES[1]),
            (P,None),(P,None),(G,1.),(P,None),(P,None),(Q,SCHEMES[2]),(P,None),(P,None),(P,None),(G,0.),(P,None),('close',None)]
        self.assertEqual(simplified,expected)
        poses=[args[0] for name,args,_ in Robot.calls if name==P]
        offsets=[(-.03,0,-.03),(0,0,-.02),(0,0,.02),(0,0,.07),(0,0,.03),(0,0,.01),(0,0,-.02),(-.05,0,-.02),(-.03,0,-.03),(0,0,-.02),(0,0,.02),(0,0,.07)]
        self.assertEqual(len(poses),len(offsets))
        for i,(pose,offset) in enumerate(zip(poses,offsets)):
            target=TARGETS[SCHEMES[i//4]]
            for actual,base,delta in zip(pose['position'],target['position'],offset):self.assertAlmostEqual(actual,base+delta)
            self.assertEqual(pose['orientation'],target['orientation'])
        for variable,scheme in zip(['RT_PICK','RT_PLACE','RT_PICK2'],SCHEMES):self.assertEqual(state[variable],TARGETS[scheme])
    def test_any_step_failure_stops(self):
        for step in range(1,30):
            with self.subTest(step=step):
                with self.assertRaises(RuntimeError):self.run_program(step)
                self.assertEqual(len(Robot.calls),step)
if __name__=='__main__':unittest.main()
