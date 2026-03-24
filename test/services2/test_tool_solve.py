from tool_test_support import ToolGeometry, samples, np
value = ToolGeometry.solve(samples())
assert np.allclose([value[k] for k in ('x', 'y', 'z')], [.02, -.03, .12])
assert value['rms_mm'] < 1e-8
assert [value[k] for k in ('rx', 'ry', 'rz')] == [0, 0, 0]
print('PASS: 四姿态标定恢复已知 TCP')
