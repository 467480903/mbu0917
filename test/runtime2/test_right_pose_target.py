"""直接右法兰坐标接口测试，无连接、无运动。"""
import unittest
from copy import deepcopy
from unittest.mock import Mock
from test_qr_correction import G2, TARGET
class Tests(unittest.TestCase):
    def test_target(self):
        r=G2.__new__(G2);r._wait_motion_done=Mock(return_value=True)
        self.assertTrue(r.右手坐标姿态运动(TARGET,末端线速度=.01))
        args=r._wait_motion_done.call_args.args
        self.assertEqual(args[1],{'cmd':'right','position':TARGET['position'],'orientation':TARGET['orientation'],'speed':.01})
        self.assertEqual(args[2],'pose')
    def test_invalid(self):
        r=G2.__new__(G2);r._wait_motion_done=Mock()
        for change in [{'side':'left'},{'frame':'camera'},{'position':[float('nan'),0,0]},{'orientation':[0,0,0,0]}]:
            with self.assertRaises(ValueError):r.右手坐标姿态运动({**deepcopy(TARGET),**change})
        r._wait_motion_done.assert_not_called()
    def test_name_compatibility(self):
        r=G2.__new__(G2);r._database_motion=Mock(return_value=True)
        r.右手坐标姿态运动('existing',末端线速度=.01)
        self.assertEqual(r._database_motion.call_args.args,('movePosition','existing'))
if __name__=='__main__':unittest.main()
