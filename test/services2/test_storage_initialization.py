"""仅临时目录测试，不连接机器人或现场数据库。"""
import sqlite3
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "service2"))
from initialize_storage import initialize_storage

with tempfile.TemporaryDirectory() as directory:
    root = initialize_storage(Path(directory) / "data")
    assert all((root / name).is_dir() for name in ("program", "datas", "images"))
    database = root / "datas/robot_data.db"
    with sqlite3.connect(database) as connection:
        assert all(connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == 0
                   for name in ("joints", "positions", "map_points"))
    before = database.read_bytes()
    (root / "datas/modbus.json").write_text('[{"name":"keep"}]')
    initialize_storage(root)
    assert database.read_bytes() == before
    assert 'keep' in (root / "datas/modbus.json").read_text()
print("PASS: initialization and preservation")
