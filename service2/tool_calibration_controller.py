"""工具坐标系数据库管理及真实法兰采样；无自动采样运动。"""
import json
import threading
import time
import uuid
from tool_geometry import ToolGeometry


class ToolCalibrationController:
    def __init__(self, database, pose):
        self.database = database
        self.pose = pose
        self._samples = {}
        self._lock = threading.RLock()
        with database._lock:
            connection = database._mem_conn
            connection.execute('CREATE TABLE IF NOT EXISTS tool_frames (name TEXT PRIMARY KEY, side TEXT NOT NULL, samples TEXT NOT NULL, value TEXT NOT NULL)')
            connection.execute('CREATE TABLE IF NOT EXISTS active_tool_frames (side TEXT PRIMARY KEY, name TEXT NOT NULL)')
            identity = dict.fromkeys(('x', 'y', 'z', 'rx', 'ry', 'rz'), 0.)
            connection.execute('INSERT OR IGNORE INTO tool_frames VALUES (?,?,?,?)', ('tool0', 'both', '[]', json.dumps(identity)))
            for side in ('left', 'right'):
                connection.execute('INSERT OR IGNORE INTO active_tool_frames VALUES (?,?)', (side, 'tool0'))
            connection.commit()
            database._sync_to_file()

    @staticmethod
    def _side(side):
        if side not in ('left', 'right'):
            raise ValueError('请选择左手或右手')
        return side

    def list_frames(self):
        with self.database._lock:
            connection = self.database._mem_conn
            rows = connection.execute('SELECT name,side,samples,value FROM tool_frames ORDER BY name').fetchall()
            active = dict(connection.execute('SELECT side,name FROM active_tool_frames'))
        return {'items': [dict(name=r[0], side=r[1], samples=json.loads(r[2]), value=json.loads(r[3])) for r in rows], 'active': active}

    def get_frame(self, name, side):
        self._side(side)
        with self.database._lock:
            row = self.database._mem_conn.execute('SELECT side,value FROM tool_frames WHERE name=?', (name,)).fetchone()
        if not row or row[0] not in (side, 'both'):
            raise ValueError('工具不存在或不属于当前机械臂')
        return json.loads(row[1])

    def capture(self, side):
        self._side(side)
        pose = self.pose.get_current_pose(side)
        ToolGeometry.vector(pose['position'], 3)
        ToolGeometry.rotation(pose['orientation'])
        with self._lock:
            now = time.monotonic()
            self._samples = {k: v for k, v in self._samples.items() if now-v['clock'] < 900}
            if len(self._samples) >= 256:
                raise ValueError('采样缓存已满，请稍后重试')
            token = uuid.uuid4().hex
            self._samples[token] = {'side': side, 'pose': pose, 'clock': now}
        return {'token': token, 'side': side, **pose, 'captured_at': time.time()}

    def save(self, name, side, tokens):
        self._side(side)
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or name.strip().lower() == 'tool0':
            raise ValueError('名称应为 1–80 字符，不能覆盖 tool0')
        if not isinstance(tokens, list) or len(tokens) != 4 or len(set(tokens)) != 4:
            raise ValueError('需要四个独立捕捉的坐标点')
        with self._lock:
            records = [self._samples.get(token) for token in tokens]
            if any(not r or r['side'] != side or time.monotonic()-r['clock'] > 900 for r in records):
                raise ValueError('采样已过期或左右手不一致，请重新捕捉')
            samples = [r['pose'] for r in records]
            value = ToolGeometry.solve(samples)
            with self.database._lock:
                connection = self.database._mem_conn
                if connection.execute('SELECT 1 FROM tool_frames WHERE name=?', (name.strip(),)).fetchone():
                    raise ValueError('名称已存在，请使用新名称')
                connection.execute('INSERT INTO tool_frames VALUES (?,?,?,?)',
                                   (name.strip(), side, json.dumps(samples), json.dumps(value)))
                connection.commit()
                self.database._sync_to_file()
            for token in tokens:
                del self._samples[token]
        return value

    def use(self, name, side):
        with self._lock:
            self.get_frame(name, side)
            with self.database._lock:
                self.database._mem_conn.execute('UPDATE active_tool_frames SET name=? WHERE side=?', (name, side))
                self.database._mem_conn.commit()
                self.database._sync_to_file()

    def delete(self, name):
        with self._lock, self.database._lock:
            connection = self.database._mem_conn
            if name == 'tool0':
                raise ValueError('默认 tool0 不允许删除')
            if connection.execute('SELECT 1 FROM active_tool_frames WHERE name=?', (name,)).fetchone():
                raise ValueError('工具正在使用，请先切换为 tool0')
            if connection.execute('DELETE FROM tool_frames WHERE name=?', (name,)).rowcount != 1:
                raise ValueError('工具不存在')
            connection.commit()
            self.database._sync_to_file()

    def current(self, side):
        self._side(side)
        name = self.list_frames()['active'][side]
        flange = self.pose.get_current_pose(side)
        return {'name': name, 'side': side, **ToolGeometry.tcp_pose(flange, self.get_frame(name, side))}
