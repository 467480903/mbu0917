from tempfile import TemporaryDirectory
from tool_test_support import controller
with TemporaryDirectory() as directory:
    tool = controller(directory)
    tokens = [tool.capture('left')['token'] for _ in range(4)]
    for name, side, ids in [('tool0','left',tokens), ('a','right',tokens), ('a','left',[tokens[0]]*4)]:
        try:
            tool.save(name, side, ids)
            raise AssertionError('非法采样不应保存')
        except ValueError:
            pass
    tool._samples[tokens[0]]['clock'] -= 901
    try:
        tool.save('expired', 'left', tokens)
        raise AssertionError('过期采样不应保存')
    except ValueError:
        pass
print('PASS: 捕捉令牌、机械臂、名称及有效期验证')
