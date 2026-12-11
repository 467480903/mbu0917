"""流程图持久化、Python 源码生成与串行调度；不直接调用机器人接口。"""
import ast
import json
import math
import os
import re
import sys
import tempfile
import threading
import traceback
from pathlib import Path


class FlowStopped(BaseException):
    pass


class FlowProgram:
    def __init__(self, directory, publisher):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.publisher = publisher
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.scope = None
        self.active = ''
        self.state = 'idle'
        self.error = ''
        self.revision = 0
        self.graph = {'nodes': [], 'edges': []}
        path = self.directory / 'flow.json'
        if path.exists():
            saved = json.loads(path.read_text(encoding='utf-8'))
            self.graph = self.validate(saved['graph'])
            self.revision = saved.get('revision', 0)

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    @staticmethod
    def validate(graph):
        if not isinstance(graph, dict):
            raise ValueError('流程必须是对象')
        nodes, edges = graph.get('nodes'), graph.get('edges')
        if not isinstance(nodes, list) or not isinstance(edges, list) or len(nodes) > 100:
            raise ValueError('节点和连线必须是数组，最多 100 个节点')
        ids, init_count, clean = set(), 0, []
        for node in nodes:
            name = node.get('id', '')
            if not isinstance(name, str) or not re.fullmatch(r'node_[a-zA-Z0-9_]{1,64}', name) or name in ids:
                raise ValueError('节点函数名无效或重复')
            if node.get('kind') not in ('init', 'block'):
                raise ValueError('未知节点类型')
            init_count += node['kind'] == 'init'
            code = node.get('code', '')
            if not isinstance(code, str) or len(code) > 100000:
                raise ValueError('节点代码过长或格式错误')
            tree = ast.parse(code or 'pass', filename='flow:' + name)
            for item in ast.walk(tree):
                if isinstance(item, ast.Name) and item.id.startswith('_flow_'):
                    raise ValueError('_flow_ 前缀为调度器保留变量')
            compile(code or 'pass', 'flow:' + name, 'exec')
            for axis in ('x', 'y'):
                val = node.get(axis)
                if type(val) not in (int, float) or not math.isfinite(val) or not 0 <= val <= 6000:
                    raise ValueError('节点坐标必须在 0～6000 之间')
            label = node.get('label', name)
            if not isinstance(label, str) or not label.strip() or len(label) > 80:
                raise ValueError('节点名称必须为 1～80 个字符')
            clean.append({key: node[key] for key in ('id', 'kind', 'x', 'y')} | {'label': label, 'code': code})
            ids.add(name)
        if init_count > 1:
            raise ValueError('全局初始化节点只能有一个')
        incoming, outgoing, links = set(), set(), []
        init_ids = {n['id'] for n in clean if n['kind'] == 'init'}
        for edge in edges:
            a, b = edge.get('from'), edge.get('to')
            if a not in ids or b not in ids or a == b or b in init_ids:
                raise ValueError('连线端点无效；初始化节点只能作为入口')
            if a in outgoing or b in incoming:
                raise ValueError('每个节点只能连接一个输入和一个输出')
            outgoing.add(a); incoming.add(b)
            links.append({'from': a, 'to': b})
        return {'nodes': clean, 'edges': links}

    @staticmethod
    def generate(graph):
        successors = {e['from']: e['to'] for e in graph['edges']}
        lines = ['#!/usr/bin/env python3', '# 自动生成；编辑和保存请使用流程图页面。',
                 'import time as _flow_time', '_flow_next = ""', '']
        for node in graph['nodes']:
            lines += [f"# 节点 {node['id']} x={node['x']} y={node['y']}",
                      f"def {node['id']}():", '    global _flow_next',
                      f"    if _flow_next != {node['id']!r}:", '        return',
                      f"    exec(compile({node['code'] or 'pass'!r}, {'flow:' + node['id']!r}, 'exec'), globals())",
                      f"    _flow_next = {successors.get(node['id'], '')!r}", '']
        lines += ['def _flow_scan():', '    _flow_selected = _flow_next']
        for node in graph['nodes']:
            lines += [f"    if _flow_selected == {node['id']!r}:", f"        {node['id']}()"]
        lines += ['', 'if __name__ == "__main__":',
                  '    # 默认不启动任何节点；由 MQTT 服务设置 _flow_next。',
                  '    while True:', '        _flow_scan()', '        _flow_time.sleep(0.2)', '']
        return '\n'.join(lines)

    def _write(self, filename, text):
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.directory, delete=False) as out:
            out.write(text)
            temporary = out.name
        try:
            os.replace(temporary, self.directory / filename)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def snapshot(self, include_graph=False):
        with self.lock:
            result = {'state': self.state, 'running': self.running, 'active': self.active,
                      'error': self.error, 'revision': self.revision}
            if include_graph:
                result['graph'] = self.graph
            return result

    def emit(self):
        self.publisher({'command': 'flow_event', 'success': True, **self.snapshot()})

    def save(self, graph, revision):
        checked = self.validate(graph)
        with self.lock:
            if self.running:
                raise ValueError('请先停止流程，再修改或保存')
            if revision != self.revision:
                raise ValueError('流程已被其他页面修改，请重新加载')
            # JSON 是唯一数据源；Python 文件可随时从 JSON 再生成。
            self._write('flow.py', self.generate(checked))
            self._write('flow.json', json.dumps({'revision': self.revision + 1, 'graph': checked}, ensure_ascii=False, indent=2))
            self.graph, self.revision = checked, self.revision + 1
            return self.snapshot(True)

    def start(self, node_id, revision):
        with self.lock:
            if revision != self.revision:
                raise ValueError('流程版本已变化，请重新加载')
            if node_id not in {n['id'] for n in self.graph['nodes']}:
                raise ValueError('请选择已保存的节点')
            if self.running:
                if self.state != 'waiting':
                    raise ValueError('已有节点正在执行，请等待结束或停止')
                self.scope['_flow_next'] = node_id
                self.state = 'running'
                return self.snapshot()
            self.stop_event.clear()
            self.error = ''
            self.state = 'running'
            self.thread = threading.Thread(target=self._execute, args=(node_id,), daemon=True, name='flow-program')
            self.thread.start()
            return self.snapshot()

    def stop(self):
        with self.lock:
            if self.running:
                self.state = 'stopping'
                self.stop_event.set()
            return self.snapshot()

    def _trace(self, frame, event, arg):
        if event == 'line' and frame.f_code.co_filename.startswith('flow:') and self.stop_event.is_set():
            raise FlowStopped()
        return self._trace

    def _execute(self, node_id):
        old_trace = sys.gettrace()
        try:
            self.scope = {'__name__': 'flow_program', '__file__': str(self.directory / 'flow.py')}
            exec(compile(self.generate(self.graph), 'flow:generated', 'exec'), self.scope)
            sys.settrace(self._trace)
            init = next((n['id'] for n in self.graph['nodes'] if n['kind'] == 'init'), None)
            # 新会话先初始化一次，所有程序块共享同一 globals。
            if init:
                self.active = init
                self.emit()
                self.scope['_flow_next'] = init
                self.scope[init]()
            self.scope['_flow_next'] = self.scope['_flow_next'] if node_id == init else node_id
            while not self.stop_event.is_set():
                with self.lock:
                    self.active = self.scope['_flow_next']
                    self.state = 'running' if self.active else 'waiting'
                self.emit()
                self.scope['_flow_scan']()
                if self.stop_event.wait(0.2):
                    break
            self.state = 'stopped'
        except FlowStopped:
            self.state = 'stopped'
        except BaseException as error:
            self.state, self.error = 'error', f'{type(error).__name__}: {error}'
            traceback.print_exc()
        finally:
            sys.settrace(old_trace)
            self.active = ''
            self.scope = None
            # 此消息 running 明确为 False；线程即将退出。
            self.publisher({'command': 'flow_event', 'success': self.state != 'error',
                            **self.snapshot(), 'running': False})
