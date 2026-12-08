"""仅用假机器人验证 b1208 顺序和坐标；绝不连接 MQTT。"""
import runpy,sys,types,unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
PROGRAM=ROOT/'1208/programs/sl_pick_b1208.py'
if not PROGRAM.exists():PROGRAM=Path('/data/g2_traditional/program/sl_pick_b1208.py')
TARGET={'position':[.45,-.37,.89],'orientation':[0,0,0,1],'side':'right','frame':'base_link','controlled_point':'flange'}
class Robot:
    calls=[];fail=False
    def __init__(self,**kw):pass
    def __getattr__(self,name):
        def call(*args,**kw):
            self.calls.append((name,deepcopy(args),deepcopy(kw)))
            if name=='二维码纠正':
                if self.fail:raise RuntimeError('识别失败')
                return deepcopy(TARGET)
            return True
        return call
class Tests(unittest.TestCase):
    def run_program(self,fail=False):
        Robot.calls=[];Robot.fail=fail
        fake=types.ModuleType('runtime2');fake.G2=Robot
        with patch.dict(sys.modules,{'runtime2':fake}):runpy.run_path(str(PROGRAM))
    def test_sequence(self):
        self.run_program()
        names=[x[0] for x in Robot.calls]
        self.assertEqual(names,['全身关节运动','底盘地图点运动','二维码纠正','夹爪','全身关节运动','右手坐标姿态运动','右手坐标姿态运动','右手坐标姿态运动','夹爪','右手坐标姿态运动','close'])
        poses=[x[1][0] for x in Robot.calls if x[0]=='右手坐标姿态运动']
        for actual,expected in zip(poses,[[.42,-.37,.86],[.45,-.37,.87],[.45,-.37,.91],[.45,-.37,.96]]):
            for a,b in zip(actual['position'],expected):self.assertAlmostEqual(a,b)
            self.assertEqual(actual['orientation'],TARGET['orientation'])
        self.assertEqual(Robot.calls[3][2]['右夹爪'],1.)
        self.assertEqual(Robot.calls[8][2]['右夹爪'],0.)
    def test_correction_failure_stops(self):
        with self.assertRaises(RuntimeError):self.run_program(True)
        self.assertEqual([c[0] for c in Robot.calls],['全身关节运动','底盘地图点运动','二维码纠正'])
if __name__=='__main__':unittest.main()
