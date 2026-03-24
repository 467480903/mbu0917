from tempfile import TemporaryDirectory
from tool_test_support import controller, saved
with TemporaryDirectory() as directory:
    tool = controller(directory)
    assert tool.list_frames()['items'][0]['name'] == 'tool0'
    saved(tool)
    tool.use('test_tcp', 'left')
    assert controller(directory).list_frames()['active']['left'] == 'test_tcp'
    for name in ('tool0', 'test_tcp'):
        try:
            tool.delete(name)
            raise AssertionError('默认/正在使用的工具不得删除')
        except ValueError:
            pass
    tool.use('tool0', 'left'); tool.delete('test_tcp')
    assert len(controller(directory).list_frames()['items']) == 1
print('PASS: 保存、读取、持久化、使用及删除保护')
