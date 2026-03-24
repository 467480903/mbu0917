"""离线回归测试：仅操作临时文件，不连接 MQTT、不执行机器人程序。"""
import importlib.util
import tempfile
from pathlib import Path

root_path = Path(__file__).resolve().parent
runner = root_path / "runtime2/run.py"
if not runner.exists():
    runner = root_path.parents[1] / "runtime2/run.py"
spec = importlib.util.spec_from_file_location("runtime_runner", runner)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    framework = root / "runtime2"
    framework.mkdir()
    events = []
    manager = module.RuntimeProgramManager(framework, lambda *args: events.append(args), root / "programs")
    manager.create_program("example.py", "print('offline')\n")
    assert manager.list_programs() == ["example.py"]
    assert not (framework / "example.py").exists()
    try:
        manager.create_program("example.py")
        raise AssertionError("duplicate accepted")
    except FileExistsError:
        pass
    manager.upload_program("example.py", "value = 42\n")
    assert manager.read_program("example.py") == "value = 42\n"
    manager.copy_program("example.py")
    assert manager.read_main() == "# 本文件内容复制自用户程序：example.py\nvalue = 42\n"
    for invalid in ("../bad.py", "/tmp/bad.py", "main.py", "RUN.PY", ".hidden.py", "a\\b.py"):
        try:
            manager.create_program(invalid)
            raise AssertionError(invalid)
        except ValueError:
            pass
    (manager.program_dir / "link.py").symlink_to(manager.main_file)
    assert "link.py" not in manager.list_programs()
    try:
        manager.read_program("link.py")
        raise AssertionError("symlink accepted")
    except ValueError:
        pass
    manager.delete_program("example.py")
    assert manager.list_programs() == []
    assert manager.main_file.exists()
print("PASS: independent directory CRUD, copy, duplicate and path guards; no motion executed")
