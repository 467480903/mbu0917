"""纯离线轨迹检查：发送函数替换为内存记录，不连接 GDK。"""
from tool_test_support import ToolGeometry, np, samples
from pose_controller import PoseController
from types import SimpleNamespace
import threading
pose = PoseController.__new__(PoseController)
pose._lock, pose.left_name, pose.right_name = threading.Lock(), 'left', 'right'
pose.max_step_cm = .1
pose.agibot_gdk = SimpleNamespace(EndEffectorControlGroup=SimpleNamespace(kLeftArm=1, kRightArm=2))
pose._find_pose = lambda name: samples()[0]
trajectory = []
pose._send_trajectory = lambda points, group, stop: trajectory.extend(points) or True
tool = ToolGeometry.solve(samples())
assert pose.move_tool_relative('left', [0, 0, 0], [0, 0, 5], tool)
assert len(trajectory) > 1
for point in trajectory:
    assert np.allclose(ToolGeometry.tcp_pose(point, tool)['position'], [.5, .1, .8])
assert not np.allclose(trajectory[0]['position'], trajectory[-1]['position'])
print('PASS: 绕 TCP 旋转的每个法兰轨迹点均保持工具尖端不动')
