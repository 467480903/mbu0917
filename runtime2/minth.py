#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 MQTT 调用 services2 的 G2 中文用户层 API。"""

import json
import math
import threading
import time
import uuid

try:
    import paho.mqtt.client as mqtt
except ImportError:  # 纯模拟测试不要求安装 paho-mqtt
    mqtt = None


class G2Error(RuntimeError):
    """G2 用户层基础异常。"""


class MqttPublishError(G2Error):
    """MQTT 发布失败。"""


class ResponseTimeoutError(G2Error):
    """等待服务层反馈超时。"""


class G2:
    """G2 机器人中文控制接口。

    运动方法发布 MQTT 后阻塞等待与请求时间戳匹配的完成反馈。
    一个实例同一时刻只执行一个同步请求。
    """

    BASE_REQUEST = "/humanoid/base/request/"
    BASE_RESPONSE = "/humanoid/base/response/"
    JOINT_REQUEST = "/humanoid/joint/request/"
    JOINT_RESPONSE = "/humanoid/joint/response/"
    POSE_REQUEST = "/humanoid/pose/request/"
    POSE_RESPONSE = "/humanoid/pose/response/"
    EE_REQUEST = "/humanoid/ee/request/"
    EE_RESPONSE = "/humanoid/ee/response/"
    TTS_REQUEST = "/humanoid/tts/request/"
    TTS_RESPONSE = "/humanoid/tts/response/"
    CAMERA_REQUEST = "/humanoid/camera/request/"
    CAMERA_RESPONSE = "/humanoid/camera/response/"
    MAPTEST_REQUEST = "/humanoid/maptest/request/"
    MAPTEST_RESPONSE = "/humanoid/maptest/response/"
    DB_REQUEST = "/humanoid/db/request/"
    DB_RESPONSE = "/humanoid/db/response/"
    SYNC_REQUEST = "/humanoid/sync/request/"
    SYNC_RESPONSE = "/humanoid/sync/response/"
    SYNC_DATA = "/humanoid/sync/data/"
    VISION_REQUEST = "/humanoid/vision/calibration/request"
    VISION_RESPONSE = "/humanoid/vision/calibration/response"
    QR_CORRECTION_MODES = {"2图5采": "_qr_correct_two_tags_five_samples"}
    DONE = "/humanoid/done/"

    def __init__(
        self,
        broker="localhost",
        port=1883,
        timeout=120.0,
        client_id=None,
        mqtt_client=None,
    ):
        self.broker = broker
        self.port = int(port)
        self.timeout = float(timeout)
        self._connected = threading.Event()
        self._request_lock = threading.Lock()
        self._response_event = threading.Event()
        self._expected = None
        self._response = None
        self._last_timestamp = 0
        self._timestamp_lock = threading.Lock()
        self._pending_base_motion = None

        if mqtt_client is None:
            if mqtt is None:
                raise RuntimeError("真实 MQTT 连接需要安装 paho-mqtt")
            mqtt_client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id or f"runtime2_{uuid.uuid4().hex[:12]}",
            )
        self._client = mqtt_client
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message
        self._client.connect(self.broker, self.port, 60)
        self._client.loop_start()
        if not self._connected.wait(5.0):
            self.close()
            raise ConnectionError(f"无法连接 MQTT broker {self.broker}:{self.port}")

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        is_failure = (
            reason_code.is_failure
            if hasattr(reason_code, "is_failure")
            else reason_code != 0
        )
        if is_failure:
            return
        for topic in (
            self.BASE_RESPONSE, self.JOINT_RESPONSE, self.POSE_RESPONSE,
            self.EE_RESPONSE, self.TTS_RESPONSE, self.CAMERA_RESPONSE, self.DB_RESPONSE, self.MAPTEST_RESPONSE,
            self.SYNC_RESPONSE, self.SYNC_DATA, self.VISION_RESPONSE, self.DONE,
        ):
            client.subscribe(topic, qos=2)
        self._connected.set()

    def _on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        expected = self._expected
        if expected is None or message.topic not in expected["topics"]:
            return
        if message.topic == self.VISION_RESPONSE and (getattr(message, "retain", False) or payload.get("time") != expected["time"]):
            return
        if payload.get("cmd") != expected["cmd"]:
            return
        if payload.get("time") not in (None, expected["time"]):
            return
        if payload.get("type") not in (None, expected.get("type")):
            return
        if expected.get("name") and payload.get("name") not in (None, expected["name"]):
            return
        if message.topic == self.DONE:
            text = json.dumps(payload, ensure_ascii=False)
            print(f"[runtime2] MQTT {message.topic}: {text}")
        self._response = payload
        self._response_event.set()

    def _next_timestamp(self):
        with self._timestamp_lock:
            current = int(time.time() * 1000)
            self._last_timestamp = max(current, self._last_timestamp + 1)
            return time.strftime("%Y%m%d%H%M%S", time.localtime(self._last_timestamp / 1000)) + f"{self._last_timestamp % 1000:03d}"

    def _publish(self, topic, payload, qos=2):
        text = json.dumps(payload, ensure_ascii=False)
        print(f"[runtime2] MQTT {topic}: {text}")
        info = self._client.publish(topic, text, qos=qos)
        success_code = mqtt.MQTT_ERR_SUCCESS if mqtt is not None else 0
        if getattr(info, "rc", success_code) != success_code:
            raise MqttPublishError(f"MQTT 发布失败: {topic}")

    def _publish_and_wait(self, topic, payload, response_topics, cmd,
                          response_type=None, name=None, timeout=None):
        with self._request_lock:
            timestamp = payload.setdefault("time", self._next_timestamp())
            self._response = None
            self._response_event.clear()
            self._expected = {
                "topics": set(response_topics), "cmd": cmd, "time": timestamp,
                "type": response_type, "name": name,
            }
            try:
                self._publish(topic, payload)
                if not self._response_event.wait(self.timeout if timeout is None else timeout):
                    raise ResponseTimeoutError(f"等待 {cmd} 反馈超时")
                response = self._response or {}
                if response.get("success") is False or response.get("result") is False:
                    if topic == self.VISION_REQUEST:
                        error = G2Error("二维码纠正失败：" + str(response.get("error", "未知错误")))
                        error.details = response
                        raise error
                    raise G2Error(f"服务层执行失败: {response}")
                return response
            finally:
                self._expected = None

    def _wait_motion_done(self, topic, payload, command_type, timeout=None):
        self._publish_and_wait(topic, payload, {self.DONE}, payload["cmd"],
                               command_type, timeout=timeout)
        return True

    @staticmethod
    def _validate_number(name, value):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise TypeError(f"{name} 必须是数值")
        return float(value)

    @classmethod
    def _parse_offset(cls, value):
        if isinstance(value, dict):
            position = value.get("position", value.get("offset"))
            if position is None:
                position = [value.get("x", 0), value.get("y", 0), value.get("z", 0)]
            rotation = value.get("rotation", [value.get("rx", 0), value.get("ry", 0), value.get("rz", 0)])
        else:
            position, rotation = value, [0, 0, 0]
        if not isinstance(position, (list, tuple)) or len(position) != 3:
            raise ValueError("偏移量必须包含 3 个位置分量")
        if not isinstance(rotation, (list, tuple)) or len(rotation) != 3:
            raise ValueError("旋转量必须包含 3 个角度分量")
        return [cls._validate_number("偏移量", item) for item in position], [cls._validate_number("旋转量", item) for item in rotation]

    def 底盘相对运动(self, 前后=0, 左右=0, 转角=0, timeout=None):
        """执行底盘相对运动；未传入的运动分量按 0 处理。"""
        self._require_base_idle()
        payload = {"cmd": "relative", "x": self._validate_number("前后", 前后),
                   "y": self._validate_number("左右", 左右), "rotate": self._validate_number("转角", 转角)}
        return self._wait_motion_done(self.BASE_REQUEST, payload, "base", timeout)

    def 底盘地图点运动(self, 点位序号, timeout=None):
        self._require_base_idle()
        payload = {"cmd": "point", "name": str(点位序号)}
        return self._wait_motion_done(self.BASE_REQUEST, payload, "base", timeout)

    def 底盘到点运动不等待(self, 点位序号, timeout=None):
        """启动地图点位导航，确认命令已下发后立即返回。"""
        if self._pending_base_motion is not None:
            raise G2Error("已有未等待完成的底盘到点运动，请先调用 等待底盘运动结束()")

        name = str(点位序号)
        payload = {"cmd": "point_no_wait", "name": name}
        self._publish_and_wait(
            self.BASE_REQUEST, payload, {self.DONE}, "point_no_wait",
            "base", timeout=timeout,
        )
        self._pending_base_motion = {"name": name, "time": payload["time"]}
        return True

    def 等待底盘运动结束(self, timeout=None):
        """等待此前由 ``底盘到点运动不等待`` 启动的导航任务结束。"""
        if self._pending_base_motion is None:
            raise G2Error("当前没有需要等待的底盘到点运动")

        if self._pending_base_motion.get("kind") == "relative":
            raise G2Error("请调用 等待底盘相对运动结束()")
        wait_timeout = self.timeout if timeout is None else self._validate_number("等待超时", timeout)
        if wait_timeout <= 0:
            raise ValueError("等待超时必须大于 0")
        payload = {
            "cmd": "wait_motion",
            "name": self._pending_base_motion["name"],
            "source_time": self._pending_base_motion["time"],
            "timeout": wait_timeout,
        }
        try:
            self._publish_and_wait(
                self.BASE_REQUEST, payload, {self.DONE}, "wait_motion",
                "base", timeout=wait_timeout + 5.0,
            )
        except (MqttPublishError, ResponseTimeoutError):
            raise
        except G2Error:
            self._pending_base_motion = None
            raise
        self._pending_base_motion = None
        return True

    def 底盘相对运动带速度(self, 前后, 左右, 转角, 线速度, 角速度, timeout=None):
        self._require_base_idle()
        payload = {"cmd": "relative2", "x": self._validate_number("前后", 前后),
                   "y": self._validate_number("左右", 左右), "rotate": self._validate_number("转角", 转角),
                   "vel_line": self._validate_number("线速度", 线速度),
                   "vel_rotate": self._validate_number("角速度", 角速度)}
        return self._wait_motion_done(self.BASE_REQUEST, payload, "base", timeout)

    def _require_base_idle(self):
        if self._pending_base_motion is not None:
            raise G2Error("已有未等待完成的底盘运动，请先等待或停止")

    def 底盘相对运动带速度不等待(self, 前后, 左右, 转角, 线速度, 角速度, timeout=None):
        """地图 X/Y 位移 mm，相对起始朝向转角 deg；速度 m/s、deg/s。
        
        timeout 为任务执行上限。返回仅表示后台任务已接受。
        """
        self._require_base_idle()
        duration = self.timeout if timeout is None else self._validate_number("执行超时", timeout)
        values = [self._validate_number(name, value) for name, value in (
            ("前后", 前后), ("左右", 左右), ("转角", 转角),
            ("线速度", 线速度), ("角速度", 角速度), ("执行超时", duration))]
        if not all(math.isfinite(value) for value in values) or min(values[3:]) <= 0:
            raise ValueError("参数必须有限，速度和执行超时必须大于零")
        task_id = uuid.uuid4().hex
        payload = {"cmd": "relative2_no_wait", "task_id": task_id,
                   "x": values[0], "y": values[1], "rotate": values[2],
                   "vel_line": values[3], "vel_rotate": values[4],
                   "motion_timeout": duration}
        # 即使接收回包超时，也保留编号用于停止或查询，防止重复启动。
        self._pending_base_motion = {"kind": "relative", "task_id": task_id}
        self._publish_and_wait(self.BASE_REQUEST, payload, {self.DONE},
                               "relative2_no_wait", "base", timeout=self.timeout)
        return True

    @staticmethod
    def 点位偏航(点位):
        """将地图点位的 xyzw 四元数转换为偏航弧度。"""
        x, y, z, w = map(float, 点位["orientation"])
        norm = math.sqrt(x*x + y*y + z*z + w*w)
        if not math.isfinite(norm) or norm < 1e-9:
            raise ValueError("地图点位四元数无效")
        x, y, z, w = x/norm, y/norm, z/norm, w/norm
        return math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))

    def 相对运动到点不等待(self, 起点名称, 终点名称, 线速度=0.05, 角速度=10.0,
                         timeout=None):
        """按两地图点的差值启动异步运动，随后调用 等待底盘相对运动结束。

        每次调用时自动读取当前地图点位，并检查起点和终点。
        线速度单位 m/s，角速度单位 deg/s。
        """
        self._require_base_idle()
        地图点位 = {str(点["name"]): 点 for 点 in self.读取地图点位(timeout=timeout)}
        起点名称, 终点名称 = str(起点名称), str(终点名称)
        for 名称 in (起点名称, 终点名称):
            if 名称 not in 地图点位:
                raise ValueError("地图缺少点位 " + 名称)
            if not all(math.isfinite(float(v)) for v in 地图点位[名称]["position"]):
                raise ValueError("地图点位位置无效 " + 名称)
        起点, 终点 = 地图点位[起点名称], 地图点位[终点名称]
        # 地图轴向位移，米转换为毫米。
        dx = (float(终点["position"][0]) - float(起点["position"][0])) * 1000
        dy = (float(终点["position"][1]) - float(起点["position"][1])) * 1000
        dyaw = (self.点位偏航(终点) - self.点位偏航(起点) + math.pi) % (2*math.pi) - math.pi
        return self.底盘相对运动带速度不等待(
            dx, dy, math.degrees(dyaw), 线速度, 角速度, timeout=timeout)

    def 等待底盘相对运动结束(self, timeout=None):
        """等待此前相对运动任务；失败抛异常，超时后可重试等待或停止。"""
        pending = self._pending_base_motion
        if pending is None or pending.get("kind") != "relative":
            raise G2Error("当前没有需要等待的底盘相对运动")
        duration = self.timeout if timeout is None else self._validate_number("等待超时", timeout)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("等待超时必须为有限正数")
        self._publish_and_wait(
            self.BASE_REQUEST,
            {"cmd": "wait_relative2", "task_id": pending["task_id"], "timeout": duration},
            {self.DONE}, "wait_relative2", "base", timeout=duration + 5.0)
        self._pending_base_motion = None
        return True

    def 底盘停止(self, timeout=None):
        self._wait_motion_done(self.BASE_REQUEST, {"cmd": "stop"}, "base", timeout)
        self._pending_base_motion = None
        return True

    def 读取地图点位(self, timeout=None):
        """读取原生地图与数据库点位，同名时按导航接口采用数据库值。"""
        native = self._publish_and_wait(
            self.MAPTEST_REQUEST, {"cmd": "points"}, {self.MAPTEST_RESPONSE},
            "points", timeout=timeout).get("result", [])
        database = self._publish_and_wait(
            self.DB_REQUEST, {"cmd": "getMapPoints"}, {self.DB_RESPONSE},
            "getMapPoints", timeout=timeout).get("result", [])
        return list({str(point["name"]): point for point in native + database}.values())

    def 左夹爪原始位置(self, 位置, timeout=None):
        """GDK 原始关节位置，允许 -0.75～0；不改变旧夹爪开度接口。"""
        position = self._validate_number("左夹爪原始位置", 位置)
        if not -0.75 <= position <= 0.0:
            raise ValueError("左夹爪原始位置必须在 -0.75 到 0 之间")
        self._publish_and_wait(self.EE_REQUEST,
            {"cmd": "left_gripper_raw", "position": position},
            {self.DONE}, "left_gripper_raw", "ee", timeout=timeout)
        return True

    def 读取坐标姿态变量(self, timeout=None):
        response = self._publish_and_wait(self.DB_REQUEST, {"cmd": "getPositions"},
            {self.DB_RESPONSE}, "getPositions", timeout=timeout)
        return response.get("result", [])

    def 夹爪(self, 左夹爪=None, 右夹爪=None, timeout=None):
        if 左夹爪 is None and 右夹爪 is None:
            raise ValueError("至少指定一个夹爪位置")

        positions = {}
        for side, value in (("left", 左夹爪), ("right", 右夹爪)):
            if value is None:
                continue
            position = self._validate_number(f"{side}夹爪", value)
            if not 0.0 <= position <= 1.0:
                raise ValueError("夹爪位置必须在 0.0 到 1.0 之间")
            positions[side] = position

        if len(positions) == 2:
            self._publish_and_wait(
                self.EE_REQUEST,
                {"cmd": "both_grippers", "left": positions["left"], "right": positions["right"]},
                {self.DONE}, "both_grippers", "ee", timeout=timeout,
            )
            return True

        side, position = next(iter(positions.items()))
        cmd = f"{side}_gripper"
        self._publish_and_wait(
            self.EE_REQUEST, {"cmd": cmd, "position": position},
            {self.DONE}, cmd, "ee", timeout=timeout,
        )
        return True

    def 末端偏移量(self, 左偏移量=None, 右偏移量=None, timeout=None):
        if 左偏移量 is None and 右偏移量 is None:
            raise ValueError("至少指定一侧末端偏移量")
        for side, value in (("left", 左偏移量), ("right", 右偏移量)):
            if value is None:
                continue
            offset, rotation = self._parse_offset(value)
            self._publish_and_wait(self.POSE_REQUEST,
                                   {"cmd": "relative", "side": side, "offset": offset, "rotation": rotation},
                                   {self.DONE}, "relative", "pose", timeout=timeout)
        return True

    def _database_motion(self, command, name, speed=None, linear_speed=None,
                         angular_speed=None, variable_type=None, timeout=None):
        payload = {"cmd": command, "name": str(name)}
        if variable_type is not None:
            payload["type"] = str(variable_type)
        if speed is not None:
            payload["speed"] = self._validate_number("角速度", speed)
        if linear_speed is not None:
            payload["linear_speed"] = self._validate_number("末端线速度", linear_speed)
        if angular_speed is not None:
            payload["angular_speed"] = self._validate_number("末端角速度", angular_speed)
        self._publish_and_wait(self.DB_REQUEST, payload, {self.DB_RESPONSE}, command,
                               name=str(name), timeout=timeout)
        return True

    def 全身关节运动(self, 关节变量, 角速度=None, timeout=None):
        return self._database_motion(
            "moveJoint", 关节变量, speed=角速度,
            variable_type="whole_body", timeout=timeout)

    def 左手关节运动(self, 左手关节变量, 角速度=None, timeout=None):
        return self._database_motion(
            "moveJoint", 左手关节变量, speed=角速度,
            variable_type="left_arm", timeout=timeout)

    def 右手关节运动(self, 右手关节变量, 角速度=None, timeout=None):
        return self._database_motion(
            "moveJoint", 右手关节变量, speed=角速度,
            variable_type="right_arm", timeout=timeout)

    def 单关节变量运动(self, 单关节变量, 角速度=None, timeout=None):
        """运动到数据库中保存的单关节变量。"""
        return self._database_motion(
            "moveJoint", 单关节变量, speed=角速度,
            variable_type="single_joint", timeout=timeout)

    def 左手坐标姿态运动(self, 左手坐标姿态变量, 末端线速度=None, 末端角速度=None, timeout=None):
        return self._database_motion("movePosition", 左手坐标姿态变量,
                                     linear_speed=末端线速度, angular_speed=末端角速度,
                                     variable_type="left", timeout=timeout)

    def 右手坐标姿态运动(self, 右手坐标姿态变量, 末端线速度=None, 末端角速度=None, timeout=None):
        if isinstance(右手坐标姿态变量, dict):
            return self._right_pose_target(右手坐标姿态变量, 末端线速度, 末端角速度, timeout)
        return self._database_motion("movePosition", 右手坐标姿态变量,
                                     linear_speed=末端线速度, angular_speed=末端角速度, timeout=timeout)

    def _right_pose_target(self, target, linear_speed, angular_speed, timeout):
        """接受基座系右法兰 position(m)/orientation(xyzw)，等待运动完成。"""
        import math
        if target.get("side", "right") != "right" or target.get("frame", "base_link") != "base_link" or target.get("controlled_point", "flange") != "flange":
            raise ValueError("右手目标必须为基座系右法兰坐标")
        for key, size in (("position", 3), ("orientation", 4)):
            values = target.get(key)
            if not isinstance(values, (list, tuple)) or len(values) != size or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values
            ):
                raise ValueError("右手目标坐标无效：" + key)
        if abs(sum(v*v for v in target["orientation"])-1) > .001:
            raise ValueError("右手目标四元数必须归一化")
        speed = .01 if linear_speed is None else self._validate_number("末端线速度", linear_speed)
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError("末端线速度必须为有限正数")
        if angular_speed is not None:
            raise ValueError("直接坐标运动暂不支持独立设置末端角速度")
        return self._wait_motion_done(self.POSE_REQUEST,
            {"cmd": "right", "position": list(target["position"]),
             "orientation": list(target["orientation"]), "speed": speed}, "pose", timeout)

    def 单关节运动(self, 关节名称, 目标角度, 角速度=None, timeout=None):
        payload = {"cmd": "single_joint", "name": str(关节名称),
                   "value": self._validate_number("目标角度", 目标角度)}
        if 角速度 is not None:
            payload["speed"] = self._validate_number("角速度", 角速度)
        return self._wait_motion_done(self.JOINT_REQUEST, payload, "joint", timeout)

    def 单关节相对运动(self, 关节名称, 递增量, 角速度=None, timeout=None):
        """按当前关节角增加指定弧度，并等待关节运动完成反馈。"""
        payload = {"cmd": "single_joint", "name": str(关节名称),
                   "offset": self._validate_number("递增量", 递增量)}
        if 角速度 is not None:
            payload["speed"] = self._validate_number("角速度", 角速度)
        return self._wait_motion_done(self.JOINT_REQUEST, payload, "joint", timeout)

    def 读取当前全身所有关节角(self, timeout=None):
        """读取全部关节当前角度，返回 ``{关节名称: 角度(弧度)}``。"""
        response = self._publish_and_wait(
            self.JOINT_REQUEST, {"cmd": "get_current_angles"},
            {self.JOINT_RESPONSE}, "get_current_angles", timeout=timeout,
        )
        return response.get("result", {})

    def _read_current_end_pose(self, side, timeout=None):
        response = self._publish_and_wait(
            self.POSE_REQUEST, {"cmd": "get_current_pose", "side": side},
            {self.POSE_RESPONSE}, "get_current_pose", timeout=timeout,
        )
        return response.get("result")

    def 读取当前左手末端坐标姿态(self, timeout=None):
        """返回左手末端的位置和四元数姿态。"""
        return self._read_current_end_pose("left", timeout)

    def 读取当前右手末端坐标姿态(self, timeout=None):
        """返回右手末端的位置和四元数姿态。"""
        return self._read_current_end_pose("right", timeout)

    def 头部全局相机拍照(self, timeout=None):
        """驱动头部彩色全局相机拍照，返回图片的绝对保存路径。"""
        response = self._publish_and_wait(
            self.CAMERA_REQUEST, {"cmd": "capture", "camera": "kHeadColor"},
            {self.CAMERA_RESPONSE}, "capture", timeout=timeout,
        )
        return response.get("path") or response.get("result")

    def 语音输出(self, 文本内容):
        text = str(文本内容).strip()
        if not text:
            raise ValueError("语音内容不能为空")
        self._publish_and_wait(
            self.TTS_REQUEST, {"cmd": "speak", "text": text},
            {self.TTS_RESPONSE}, "speak",
        )
        return True

    def 同步数据读取(self, 变量名称, timeout=None):
        response = self._publish_and_wait(
            self.SYNC_REQUEST, {"cmd": "readData", "name": str(变量名称)},
            {self.SYNC_DATA}, "readData", name=str(变量名称), timeout=timeout,
        )
        return response.get("value")

    def 同步数据写入(self, 变量名称, 值, timeout=None):
        self._publish_and_wait(
            self.SYNC_REQUEST, {"cmd": "setData", "name": str(变量名称), "value": 值},
            {self.SYNC_RESPONSE}, "setData", name=str(变量名称), timeout=timeout,
        )
        return True

    def 二维码纠正(self, 模式="2图5采", 方案=None, timeout=None):
        """按已保存方案拍照纠正，仅返回基座系法兰目标，不运动。

        position: 米；orientation: xyzw 四元数；xyz_mm: 毫米；
        rxyz_deg: 度（R=Rz·Ry·Rx）。失败抛出异常，不返回旧坐标。
        2图5采：使用双 AprilTag、五次采样保存的方案，本次拍两帧。
        """
        if not isinstance(模式, str) or 模式 not in self.QR_CORRECTION_MODES:
            raise ValueError("不支持的二维码纠正模式；当前支持：" + "、".join(self.QR_CORRECTION_MODES))
        if not isinstance(方案, str) or not 方案.strip():
            raise ValueError("方案必须是已保存标定的名称")
        return getattr(self, self.QR_CORRECTION_MODES[模式])(方案, timeout)

    def _vision_request(self, cmd, timeout=None, **values):
        return self._publish_and_wait(
            self.VISION_REQUEST,
            {"cmd": cmd, "time": "runtime-vision-" + uuid.uuid4().hex, **values},
            {self.VISION_RESPONSE}, cmd, timeout=timeout,
        )

    def _qr_correct_two_tags_five_samples(self, name, timeout):
        listing = self._vision_request("list", timeout)
        matches = [item for item in listing.get("items", []) if item.get("name") == name]
        if len(matches) != 1:
            raise G2Error("标定方案不存在或名称不唯一：" + name)
        side = matches[0].get("side")
        if side not in ("left", "right"):
            raise G2Error("标定方案手臂信息无效：" + name)
        response = self._vision_request("test", timeout, name=name, side=side)
        target = response.get("target")
        if not isinstance(target, dict):
            raise G2Error("二维码纠正返回的目标坐标无效")
        import math
        for key, length in (("position", 3), ("orientation", 4), ("xyz_mm", 3), ("rxyz_deg", 3)):
            values = target.get(key)
            if not isinstance(values, (list, tuple)) or len(values) != length or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values
            ):
                raise G2Error("二维码纠正返回的目标坐标无效：" + key)
        return {**target, "mode": "2图5采", "scheme": name, "side": side,
                "frame": "base_link", "controlled_point": "flange",
                "quality": response.get("quality", {})}

    def close(self):
        client, self._client = self._client, None
        if client is not None:
            client.loop_stop()
            client.disconnect()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

