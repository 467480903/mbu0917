from tool_test_support import ToolGeometry, samples
bad = samples(); bad[0]['position'][0] += .1
for data in ([samples()[0]]*4, samples()[:3], bad):
    try:
        ToolGeometry.solve(data)
        raise AssertionError('无效样本不应通过')
    except ValueError:
        pass
for q in ([0, 0, 0, 0], [0, 0, float('nan'), 1]):
    try:
        ToolGeometry.rotation(q)
        raise AssertionError('无效四元数不应通过')
    except ValueError:
        pass
print('PASS: 退化、残差和非法数值拒绝')
