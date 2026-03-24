"""初始化外置运行数据；不导入 GDK、不连接 MQTT、不执行用户代码。"""
import fcntl
import json
from pathlib import Path

from database_controller import DatabaseController


def initialize_storage(root="/data/g2_traditional"):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".initialize.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name in ("program", "datas", "images"):
            (root / name).mkdir(parents=True, exist_ok=True)
        for name in ("modbus.json", "s7.json"):
            try:
                with (root / "datas" / name).open("x", encoding="utf-8") as stream:
                    json.dump([], stream)
                    stream.write("\n")
            except FileExistsError:
                pass
        database = root / "datas/robot_data.db"
        if not database.exists():
            controller = DatabaseController(str(database))
            try:
                controller.init()
            finally:
                for connection in (controller._mem_conn, controller._file_conn):
                    if connection is not None:
                        connection.close()
    return root


if __name__ == "__main__":
    print(f"[storage] 已就绪: {initialize_storage()}")
