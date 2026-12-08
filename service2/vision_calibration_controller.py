"""双 AprilTag 五次示教会话；复用主服务 GDK、相机和运动控制器。"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid
import numpy as np
from vision_geometry import VisionGeometry as G


class VisionCalibrationController:
    def __init__(self, pose, joint, camera, root, datas, should_stop):
        self.pose, self.joint, self.camera = pose,joint,camera
        self.root, self.folder = Path(root),Path(datas)/'apriltag_calibrations'
        self.should_stop = should_stop
        self.sessions, self.predictions, self.seen = {},{},{}
        self.lock = threading.RLock()
        self.parameters = Path('/data/parameters/sensor')
        self.urdf = self.root/'web/meshes/model.urdf'

    def _fingerprint(self):
        files = [self.urdf]+[self.parameters/name for name in ('intrinsic_head_front_rgb.json','intrinsic_head_front_rgb_high.json','extrinsic_end_T_head_front_rgbd.json')]
        return {str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}

    @staticmethod
    def _side(side):
        if side not in ('left','right'):
            raise ValueError('请选择左手或右手')
        return side

    @staticmethod
    def _name(name):
        if not isinstance(name,str) or not re.fullmatch(r'[\w\-\u4e00-\u9fff ]{1,60}',name) or not name.strip():
            raise ValueError('名称限 1–60 个汉字、字母、数字、空格或下划线/短横线')
        return name.strip()

    def _snapshot(self, side):
        angles = self.joint.get_current_angles()
        keys = self.joint.head_joint_keys + self.joint.waist_joint_keys
        fixed = {k:float(angles[k]) for k in keys}
        if not all(np.isfinite(v) for v in fixed.values()):
            raise ValueError('头部/腰腿状态无效')
        flange = G.transform(self.pose.get_current_pose(side))
        # 与实际 GDK 法兰交叉校验基座系和 URDF，不静默接受错误坐标约定。
        fk = G.forward(self.urdf,angles,'arm_l_end_link' if side=='left' else 'arm_r_end_link')
        mm,deg = G.difference(fk,flange)
        if mm > 15 or deg > 5:
            raise ValueError('URDF 与 GDK 法兰参考系不一致：%.1f mm / %.1f°，请检查机器人模型' % (mm,deg))
        head = G.forward(self.urdf,angles,'head_link3')
        ext = json.loads((self.parameters/'extrinsic_end_T_head_front_rgbd.json').read_text())
        ext = G.transform({'position':[ext['translation'][k] for k in 'xyz'],
                           'orientation':[ext['rotation'][k] for k in 'xyzw']})
        return {'fixed_joints':fixed,'flange':flange.tolist(),'camera_base':(head@ext).tolist(),
                'captured_at':time.time(),'frame':'base_link','controlled_point':'flange',
                'fk_check':{'mm':mm,'deg':deg}}

    @staticmethod
    def _fixed(reference, now, tolerance=.005):
        if set(reference)!=set(now) or any(abs(reference[k]-now[k])>tolerance for k in reference):
            error = ValueError('头部或腰腿角度改变，请按下表恢复标定姿态或重新开始标定')
            error.joint_comparison = {
                'tolerance_deg': float(np.degrees(tolerance)),
                'rows': [{'joint': k, 'reference_deg': float(np.degrees(reference[k])),
                          'current_deg': float(np.degrees(now[k])) if k in now else None,
                          'delta_deg': float(np.degrees(now[k]-reference[k])) if k in now else None,
                          'exceeded': k not in now or abs(now[k]-reference[k]) > tolerance}
                         for k in reference]}
            raise error

    def _observe(self, side, fixed):
        first = self._snapshot(side)
        self._fixed(fixed,first['fixed_joints'])
        frames = []
        self._diagnostic = {"frames": frames}
        for _ in range(2):
            if self.should_stop():
                raise ValueError('急停状态下不采样')
            filename = self.camera.capture('kHeadColor')
            if not filename:
                raise ValueError('头部相机拍照失败')
            # Keep the captured JPEG even if the detector crashes or times out.
            frame = {'file': filename, 'tags': {}, 'resolution': [640, 400],
                     'rgb_image': base64.b64encode((Path(self.camera.image_save_dir)/filename).read_bytes()).decode('ascii')}
            frames.append(frame)
            env = dict(os.environ); env.pop('PYTHONPATH',None)
            result = subprocess.run([str(self.root/'.venv-apriltag/bin/python'),str(self.root/'service2/vision_detect.py'),
                         str(Path(self.camera.image_save_dir)/filename)],capture_output=True,text=True,timeout=15,env=env)
            try:
                detected = json.loads(result.stdout.strip().splitlines()[-1])
            except Exception as exc:
                raise ValueError('双标签识别子进程失败：'+result.stderr[-300:]) from exc
            frame.update(detected)
            if result.returncode or not detected.get('success'):
                raise ValueError(detected.get('error','标签识别失败'))
            time.sleep(.15)
        last = self._snapshot(side)
        self._fixed(first['fixed_joints'],last['fixed_joints'],.003)
        mm,deg = G.difference(first['flange'],last['flange'])
        if mm>2 or deg>1:
            raise ValueError('拍照期间手臂移动，请停稳后重采')
        tags = {}
        for key in ('3','4'):
            a,b = (f['tags'][key]['transform'] for f in frames)
            mm,deg = G.difference(a,b)
            if mm>8 or deg>4:
                raise ValueError('两帧视觉不稳定，请停止底盘或改善光照后重采')
            average,_ = G.mean([a,b])
            tags[key] = {**frames[-1]['tags'][key],'transform':average.tolist(),'depth_m':float(average[2,3])}
        return {**last,'tags':tags,'frames':frames,'flange_pose':G.pose(last['flange']),'head_deg':np.degrees([last['fixed_joints'][k] for k in self.joint.head_joint_keys]).tolist()}

    def list_files(self):
        items = []
        if self.folder.exists():
            for path in sorted(self.folder.glob('*.json')):
                try:
                    data=json.loads(path.read_text())
                    items.append({k:data[k] for k in ('name','side','created_at','errors')})
                except (ValueError,KeyError,OSError):
                    continue
        return {'items':items,'tag_ids':[3,4],'size_mm':97}

    def start(self, side):
        self._side(side)
        snapshot = self._snapshot(side)
        now=time.monotonic()
        self.sessions={k:v for k,v in self.sessions.items() if now-v['clock']<3600}
        if len(self.sessions)>=64:
            raise ValueError('标定会话过多，请稍后重试')
        sid=uuid.uuid4().hex
        self.sessions[sid]={'side':side,'clock':now,'samples':[None]*5,
             'fixed':snapshot['fixed_joints'],'fingerprint':self._fingerprint()}
        return {'session':sid,'snapshot':snapshot}

    def _session(self, sid, side):
        item=self.sessions.get(sid)
        if not item or item['side']!=side or time.monotonic()-item['clock']>3600:
            raise ValueError('标定会话失效，请重新开始')
        if item['fingerprint']!=self._fingerprint():
            raise ValueError('内外参或机器人模型已改变，请重新开始')
        return item

    def sample(self, sid, side, index):
        if type(index)!=int or not 0<=index<5:
            raise ValueError('采样序号必须为 1–5')
        session=self._session(sid,side)
        observation=self._observe(side,session['fixed'])
        session['samples'][index]=observation
        return {'index':index,'sample':observation}

    def save(self, sid, side, name):
        name=self._name(name)
        session=self._session(sid,side)
        if any(x is None for x in session['samples']):
            raise ValueError('请先完成五次采样')
        self._diagnostic = {'frames': [f for sample in session['samples'] for f in sample.get('frames', [])]}
        solved=G.solve(session['samples'])
        record={**solved,'schema':1,'name':name,'side':side,'created_at':time.time(),
                'fixed':session['fixed'],'fingerprint':session['fingerprint'],'samples':session['samples'],
                'tag_ids':[3,4],'size_m':.097,'frame':'base_link','controlled_point':'flange'}
        self.folder.mkdir(parents=True,exist_ok=True)
        destination=self.folder/(name+'.json')
        temporary=self.folder/('.'+uuid.uuid4().hex+'.tmp')
        try:
            with temporary.open('x') as stream:
                json.dump(record,stream,ensure_ascii=False,indent=2,allow_nan=False)
                stream.flush(); os.fsync(stream.fileno())
            # link 原子创建，不覆盖同名现场文件。
            os.link(temporary,destination)
        except FileExistsError as exc:
            raise ValueError('标定名称已存在，请使用新名称') from exc
        finally:
            temporary.unlink(missing_ok=True)
        return {'name':name,'errors':solved['errors'],'path':str(destination)}

    def _load(self,name,side):
        self._side(side)
        record=json.loads((self.folder/(self._name(name)+'.json')).read_text())
        if record.get('schema')!=1 or record['side']!=side or record['fingerprint']!=self._fingerprint():
            raise ValueError('标定侧别、版本或相机/模型参数不匹配')
        return record

    def test(self,name,side):
        record=self._load(name,side)
        observation=self._observe(side,record['fixed'])
        target,quality=G.predict(record,observation)
        now=time.monotonic()
        self.predictions={k:v for k,v in self.predictions.items() if now-v['clock']<30}
        token=uuid.uuid4().hex
        self.predictions[token]={'clock':now,'name':name,'side':side,'target':target.tolist(),
            'observation':observation,'fingerprint':record['fingerprint']}
        return {'token':token,'target':G.pose(target),'quality':quality,'observation':observation,'expires_seconds':30}

    def execute(self, name, side, token, speed, received):
        # 在运动队列中调用；一次性令牌阻止 QoS 重送和超时重试引起重复动作。
        prediction=self.predictions.pop(token,None)
        if not prediction or prediction['name']!=name or prediction['side']!=side:
            raise ValueError('测试结果失效或已使用，请重新测试')
        if time.monotonic()-prediction['clock']>30 or time.monotonic()-received>5:
            raise ValueError('测试结果或执行请求过期，请重新测试')
        if not isinstance(speed,(int,float)) or not np.isfinite(speed) or not .001<=speed<=.03:
            raise ValueError('执行速度范围为 0.001–0.03 m/s')
        if self.should_stop():
            raise ValueError('急停已按下')
        record=self._load(name,side)
        # 执行前再次拍照，以识别测试后底盘或工作台移动。目标仍使用已展示的值。
        current=self._observe(side,record['fixed'])
        fresh,_=G.predict(record,current)
        mm,deg=G.difference(fresh,prediction['target'])
        if mm>5 or deg>2:
            raise ValueError('场景已变化：新目标与已显示目标不一致，请重新测试')
        target=G.pose(prediction['target'])
        distance,angle=G.difference(current['flange'],prediction['target'])
        if distance>300 or angle>45:
            raise ValueError('本次运动超过 300 mm 或 45°，请先人工示教靠近目标后重新测试')
        if self.should_stop():
            raise ValueError('急停已按下')
        move=self.pose.move_left_arm if side=='left' else self.pose.move_right_arm
        if move(target['position'],target['orientation'],speed,.3) is not True:
            raise ValueError('运动控制器返回失败')
        actual=G.transform(self.pose.get_current_pose(side))
        mm,deg=G.difference(actual,prediction['target'])
        if mm>5 or deg>3:
            raise ValueError('运动已下发但反馈未达目标：%.2f mm / %.2f°' % (mm,deg))
        return {'actual':G.pose(actual),'arrival_mm':mm,'arrival_deg':deg}

    def dispatch(self, payload):
        with self.lock:
            self._diagnostic = None
            try:
                return self._dispatch(payload)
            except Exception as exc:
                if self._diagnostic and self._diagnostic.get('frames'):
                    exc.vision_diagnostic = {**self._diagnostic, 'error': str(exc)}
                raise
            finally:
                self._diagnostic = None

    def _dispatch(self,payload):
        with self.lock:
            cmd,side=payload.get('cmd'),payload.get('side')
            if cmd=='list': return self.list_files()
            token=payload.get('time')
            now=time.monotonic()
            self.seen={k:v for k,v in self.seen.items() if now-v<3600}
            if not isinstance(token,str) or not 1<=len(token)<=128 or token in self.seen:
                raise ValueError('请求编号无效或重复')
            self.seen[token]=now
            if cmd=='start': return self.start(side)
            if cmd=='sample': return self.sample(payload.get('session'),side,payload.get('index'))
            if cmd=='save': return self.save(payload.get('session'),side,payload.get('name'))
            if cmd=='test': return self.test(payload.get('name'),side)
            if cmd=='execute': return self.execute(payload.get('name'),side,payload.get('token'),payload.get('speed',.01),payload['_received_at'])
            raise ValueError('未知视觉标定命令')
