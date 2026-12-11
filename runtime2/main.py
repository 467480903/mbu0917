# 本文件内容复制自用户程序：a1211.py
# 本文件内容复制自用户程序：a1211.py
# 本文件内容复制自用户程序：a1211.py
#!/usr/bin/env python3
# a1211：底盘相对运动与上身并行，视觉纠偏前等待底盘完成。
# 坐标均为 base_link 下的右法兰：X 向前、Z 向上；位置单位米。
import sys
from copy import deepcopy
sys.path.insert(0, "/data/mbu0917")
from runtime2 import G2
 
底盘线速度 = 0.9  # m/s
底盘角速度 = 5.0  # deg/s，沿用服务端默认值
 
 
机器人 = G2(timeout=300)
try:
    线速度 = 0.1
    角速度 = 0.6
    # 机器人.全身关节运动("W_SL_1", 角速度=角速度)
    # 机器人.底盘地图点运动("1")
    # # 机器人.语音输出("从上料机抓料")
    # RT_PICK = 机器人.二维码纠正(模式="2图5采", 方案="SL12081819", timeout=45)
    # assert RT_PICK["side"] == "right" and RT_PICK["frame"] == "base_link" and RT_PICK["controlled_point"] == "flange", "纠偏目标不是基座系右法兰"
    # 机器人.夹爪(右夹爪=1.0)
    # 机器人.全身关节运动("W_SL_2", 角速度=角速度)
    # RT_APPROACH = deepcopy(RT_PICK)
    # RT_APPROACH["position"][0] -= 0.03
    # RT_APPROACH["position"][2] -= 0.03
    # 机器人.右手坐标姿态运动(RT_APPROACH, 末端线速度=线速度)
    # RT_BELOW = deepcopy(RT_PICK)
    # RT_BELOW["position"][2] -= 0.02
    # 机器人.右手坐标姿态运动(RT_BELOW, 末端线速度=线速度)
    # RT_GRIP = deepcopy(RT_PICK)
    # RT_GRIP["position"][2] += 0.02
    # 机器人.右手坐标姿态运动(RT_GRIP, 末端线速度=线速度)
    # 机器人.夹爪(右夹爪=0.0)
    # # 从合爪位置上抬 10 cm，沿用现场原程序数值。
    # RT_LIFT = deepcopy(RT_GRIP)
    # RT_LIFT["position"][2] += 0.1
    # 机器人.右手坐标姿态运动(RT_LIFT, 末端线速度=线速度)
    # 机器人.全身关节运动("W_SL_3", 角速度=角速度)

    # 机器人.相对运动到点不等待("1", "4", 线速度=底盘线速度, 角速度=底盘角速度,
    #                      timeout=300)

    # 机器人.全身关节运动("W_SL_4", 角速度=角速度)
    # 机器人.全身关节运动("W_WQ_SL_1", 角速度=角速度)
    
    # 转运至放料工位。
    # 机器人.语音输出("往弯曲机放料")

    # 机器人.全身关节运动("W_WQ_SL_2", 角速度=角速度)
    # 机器人.全身关节运动("W_WQ_SL_3", 角速度=角速度)
    # 机器人.全身关节运动("W_WQ_SL_4", 角速度=角速度)#需要上调位置
    # 机器人.等待底盘相对运动结束(timeout=300)
    # RT_PLACE = 机器人.二维码纠正(模式="2图5采", 方案="WQXL12082002", timeout=45)
    # assert RT_PLACE["side"] == "right" and RT_PLACE["frame"] == "base_link" and RT_PLACE["controlled_point"] == "flange", "放料纠偏目标不是基座系右法兰"
    # RT_PLACE_ABOVE3 = deepcopy(RT_PLACE)
    # RT_PLACE_ABOVE3["position"][2] += 0.05
    # 机器人.右手坐标姿态运动(RT_PLACE_ABOVE3, 末端线速度=线速度)
    # RT_PLACE_ABOVE1 = deepcopy(RT_PLACE)
    # RT_PLACE_ABOVE1["position"][2] += 0.01
    # 机器人.右手坐标姿态运动(RT_PLACE_ABOVE1, 末端线速度=线速度)
    # 机器人.夹爪(右夹爪=1.0)
    # RT_PLACE_BELOW2 = deepcopy(RT_PLACE)
    # RT_PLACE_BELOW2["position"][2] -= 0.02
    # 机器人.右手坐标姿态运动(RT_PLACE_BELOW2, 末端线速度=线速度)
    # RT_PLACE_RETREAT = deepcopy(RT_PLACE_BELOW2)
    # RT_PLACE_RETREAT["position"][0] += 0.25
    # 机器人.右手坐标姿态运动(RT_PLACE_RETREAT, 末端线速度=线速度)
    
    # # 再次取料；沿用放料后已打开的右夹爪。
    # # 机器人.语音输出("从弯曲机上拿料")
    # RT_PICK2 = 机器人.二维码纠正(模式="2图5采", 方案="WQ12082002", timeout=45)
    # assert RT_PICK2["side"] == "right" and RT_PICK2["frame"] == "base_link" and RT_PICK2["controlled_point"] == "flange", "二次取料纠偏目标不是基座系右法兰"
    # RT_APPROACH2 = deepcopy(RT_PICK2)
    # RT_APPROACH2["position"][0] += 0.25
    # RT_APPROACH2["position"][2] -= 0.038
    # 机器人.右手坐标姿态运动(RT_APPROACH2, 末端线速度=线速度)
    # RT_BELOW2 = deepcopy(RT_PICK2)
    # RT_BELOW2["position"][2] -= 0.038
    # 机器人.右手坐标姿态运动(RT_BELOW2, 末端线速度=线速度)
    # RT_GRIP2 = deepcopy(RT_PICK2)
    # RT_GRIP2["position"][2] += 0.04
    # 机器人.右手坐标姿态运动(RT_GRIP2, 末端线速度=线速度)
    # 机器人.夹爪(右夹爪=0.0)
    # # 第二次合爪后向 X 正方向退让 25 cm，沿用现场原程序数值。
    # RT_LIFT2 = deepcopy(RT_GRIP2)
    # RT_LIFT2["position"][0] += 0.25
    # 机器人.右手坐标姿态运动(RT_LIFT2, 末端线速度=线速度)

    机器人.全身关节运动("W_XL_1", 角速度=角速度)
    # 机器人.语音输出("往下料机放料")
    机器人.相对运动到点不等待("4", "5", 线速度=底盘线速度, 角速度=底盘角速度,
                         timeout=300)
    
    
    


    机器人.全身关节运动("W_XL_2", 角速度=角速度)
    机器人.等待底盘相对运动结束(timeout=300)
    # RT_PLACE2 = 机器人.二维码纠正(模式="2图5采", 方案="XL", timeout=45)
    # assert RT_PLACE2["side"] == "right" and RT_PLACE2["frame"] == "base_link" and RT_PLACE2["controlled_point"] == "flange", "放料纠偏目标不是基座系右法兰"
    # RT_APPROACH3 = deepcopy(RT_PLACE2)
    # RT_APPROACH3["position"][0] -= 0.06
    # RT_APPROACH3["position"][2] += 0.06
    # 机器人.右手坐标姿态运动(RT_APPROACH3, 末端线速度=线速度)
    # RT_APPROACH3["position"][2] -= 0.04
    # 机器人.右手坐标姿态运动(RT_APPROACH3, 末端线速度=线速度)
    # 机器人.夹爪(右夹爪=1.0)
    # RT_APPROACH3["position"][2] -= 0.05
    # 机器人.右手坐标姿态运动(RT_APPROACH3, 末端线速度=线速度)
    # RT_APPROACH3["position"][1] -= 0.25
    # 机器人.右手坐标姿态运动(RT_APPROACH3, 末端线速度=线速度)
    # 机器人.全身关节运动("W_XL_3", 角速度=角速度)
    # 机器人.相对运动到点不等待("5", "6", 线速度=底盘线速度, 角速度=底盘角速度,
    #                      timeout=300)
    # 机器人.全身关节运动("W_SL_1", 角速度=角速度)
    # 机器人.等待底盘相对运动结束(timeout=300)
    # 机器人.底盘地图点运动("1")
except BaseException:
    机器人.底盘停止(timeout=10)
    raise
finally:
    机器人.close()