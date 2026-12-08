# 本文件内容复制自用户程序：sl_pick_b1208.py
#!/usr/bin/env python3
# b1208：执行本程序会运动。所有运动等待完成反馈，再继续下一步。
# 坐标均为 base_link 下的右法兰：X 向前、Z 向上；位置单位米。
import sys
from copy import deepcopy
sys.path.insert(0, "/data/mbu0917")
from runtime2 import G2

机器人 = G2(timeout=300)
速度 = 0.01
机器人.全身关节运动("W_SL_1", 角速度=0.1)
机器人.底盘地图点运动("1")
RT_PICK = 机器人.二维码纠正(模式="2图5采", 方案="SL12081819", timeout=45)
assert RT_PICK["side"] == "right" and RT_PICK["frame"] == "base_link" and RT_PICK["controlled_point"] == "flange", "纠偏目标不是基座系右法兰"
机器人.夹爪(右夹爪=1.0)
机器人.全身关节运动("W_SL_2", 角速度=0.1)
RT_APPROACH = deepcopy(RT_PICK)
RT_APPROACH["position"][0] -= 0.03
RT_APPROACH["position"][2] -= 0.03
机器人.右手坐标姿态运动(RT_APPROACH, 末端线速度=速度)
机器人.右手坐标姿态运动(RT_PICK, 末端线速度=速度)
机器人.夹爪(右夹爪=0.0)
RT_LIFT = deepcopy(RT_PICK)
RT_LIFT["position"][2] += 0.05
机器人.右手坐标姿态运动(RT_LIFT, 末端线速度=速度)
机器人.close()
