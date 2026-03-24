from tool_test_support import ToolGeometry, samples, np
value = ToolGeometry.solve(samples())
for flange in samples():
    tcp = ToolGeometry.tcp_pose(flange, value)
    assert np.allclose(tcp['position'], [.5, .1, .8])
    restored = ToolGeometry.flange_pose(tcp, value)
    assert np.allclose(restored['position'], flange['position'])
    assert restored['orientation'] == flange['orientation']
print('PASS: TCP/法兰变换及绕工具尖端旋转的几何一致性')
