# G2 右手螺丝批离线 TCP 估算

本次处理 right_arm_20260324_234044_175779.csv 的 40 段下压与抬起动作。脚本不连接 GDK，不修改示教工具或控制状态。

## 计算和复查

在 G2 上运行以下命令。依赖 NumPy 与 SciPy。

```bash
cd /data/wxf/mbu0917/service2
OPENBLAS_NUM_THREADS=1 python3 -B frecord/calibrate_tcp.py --web-dir ../web
python3 -B ../test/services2/test_frecord_tcp.py
```

程序读取 /data/g2_traditional/frecord/ 下的源记录和同名 _cycles 目录，用清单校验原始记录与切片的逐行对应关系。输出到同名 _tcp 目录。若已有结果不同，请用 --output-dir 指定新目录。省略 --web-dir 可以单独生成文件。

## 方法和限制

假定螺母固定、批头与法兰相对位置固定，每段接触同一点。在各段中用法兰 Z 高于最低点 20 mm 以上的帧计算 Fy 中位数作为基线，取 Z 距最低点不超过 2 mm 且 Fy 比基线低至少 1.5 N 的帧。这两个条件根据本次记录选择，属于候选接触判别，未用外部测量确认。40 段共 1068 帧。

法兰位置 p 以毫米为单位，R 为 xyzw 四元数对应的旋转矩阵。联立各段的 mean(p) + mean(R) d = C 求解法兰系下的批头偏移 d 和基座系中的固定触点 C。每段初始权重相同，然后用 2 mm 阈值的 Huber 损失按三维距离迭代加权。40 段全部参与。

- d = (-1.809, 113.233, 128.036) mm
- C = (794.600, -209.879, 776.527) mm
- 各段接触均值的三维残差 RMS 为 1.742 mm，最大 3.400 mm。所有候选帧 RMS 为 2.354 mm。
- 轮流留出一段，用其余 39 段重新拟合，留出段均值残差 RMS 为 1.851 mm。
- 将高度窗口改成 1 mm 和 3 mm，重新拟合所得偏移记录于 calibration.json。按整段有放回重采样 500 次，偏移各分量 2.5% 至 97.5% 分位范围约为 X [-9.68, 4.95]、Y [104.14, 121.47]、Z [123.67, 132.16] mm。这反映估计对所选动作的敏感性，无法涵盖系统性误差。接触一致性不能证明绝对精度。

## 新工具坐标系与六维力

保留此前计算的批头原点。按用户提供的回放截图，原绿色箭头为法兰 +Y，现指定为工具 +Z。取工具 X 为法兰 X，工具 Y 为法兰 −Z，构成右手系。相对法兰的工具旋转为 Rx = −90°，Ry = Rz = 0°。这是方向约定，单点拟合本身无法确定物理轴向。实际批头方向未经独立测量。

GDK 3.3.8 本机文档 `/home/agi/app/gdk/site/contents/reference/Python/robot/index.html` 将 wrenches 按 frame_names 列出并给出单位，未明确说明力矩参考点与表达坐标轴。此处假定 arm_r_end_link 的六维力以右臂法兰轴表达、关于法兰原点。若设备端实际采用不同参考系，需要按实际定义重算。

设 Q 的各列为工具坐标轴在法兰系中的分量，d 为法兰原点到批头的向量（米），R 为原始法兰至基座的旋转矩阵。按下式逐帧换算。

```text
Q = [[1, 0, 0], [0, 0, 1], [0, -1, 0]]
R_base_tcp = R @ Q
p_base_tcp_mm = p_base_flange_mm + R @ offset_mm
F_tcp = Q.T @ F
M_tcp = Q.T @ (M - cross(d, F))
```

新 Fx、Fy、Fz 分别对应原 Fx、−Fz、Fy，未取绝对值。沿绿色箭头为正，反向为负。力矩先平移参考点再转轴。未另做清零、基线扣除或重力补偿，不能把单个 Fz 读数直接等同于接触压力。接触判定仍使用原始 Fy 和法兰高度。

## 文件与单位

tcp_01.csv 至 tcp_40.csv 共 4138 行数据。原始 28 列包含法兰位姿、原始六维力、关节角等，原样保留。schema_version 为 2。

| 需要读取的数据 | CSV 列 |
|---|---|
| 批头力，N | `tcp_Fx_N`、`tcp_Fy_N`、`tcp_Fz_N` |
| 批头力矩，N·m | `tcp_Mx_Nm`、`tcp_My_Nm`、`tcp_Mz_Nm` |
| 基座系中的批头位姿 | `tcp_x_mm` 等位置，`tcp_rx_deg` 等欧拉角，`tcp_qx` 等 xyzw 四元数 |
| 候选接触状态、距估计触点的距离 | `contact_candidate`、`distance_to_nut_mm` |

calibration.json 的 value 对应米和弧度，offset_mm 与 nut_mm 以毫米表示。工具姿态按 Rz Ry Rx 定义，连续计算建议使用四元数，欧拉角在 ±180° 处会跳变。旧版 tool_geometry.py 仅处理平移，无法直接用它换算新版工具姿态。

[回放页面](http://10.20.15.4:8002/frecord_play.html) 支持切换批头和法兰的位姿及六维力，选择单个分量或合力曲线。位置曲线的高度沿基座 Z，六维力沿当前所选坐标系。批头箭头为红 X、蓝 Y、绿 Z。上位机工具页只读显示该离线工具。
