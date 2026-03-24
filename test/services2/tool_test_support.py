"""只用于离线测试的已知几何数据；不导入 GDK，不发送 MQTT。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'service2'))
import numpy as np
from tool_geometry import ToolGeometry
from tool_calibration_controller import ToolCalibrationController
from database_controller import DatabaseController


def samples():
    tip, fixed = np.array([.02, -.03, .12]), np.array([.5, .1, .8])
    qs = [[0, 0, 0, 1], [.5, 0, 0, 3**.5/2],
          [0, .5, 0, 3**.5/2], [0, 0, .5, 3**.5/2]]
    return [{'position': (fixed-ToolGeometry.rotation(q) @ tip).tolist(),
             'orientation': q} for q in qs]


class SamplePose:
    def __init__(self):
        self.index = 0

    def get_current_pose(self, side):
        value = samples()[self.index % 4]
        self.index += 1
        return value


def controller(directory):
    db = DatabaseController(str(Path(directory)/'test.db'))
    db.init()
    return ToolCalibrationController(db, SamplePose())


def saved(tool):
    tokens = [tool.capture('left')['token'] for _ in range(4)]
    return tool.save('test_tcp', 'left', tokens)
