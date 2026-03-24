# agiBot-G2 人形机器人控制系统

## 工具坐标系标定（2026-12-07）

网页「数据 → 工具坐标系」支持查询、新增、删除、使用。默认 `tool0`
是左右手通用的法兰原点，六项偏移均为 0，不能删除或覆盖。
新增弹窗选择机械臂，将工具尖端对准同一固定点，以四种不同手腕姿态分别
点击「捕捉点 1–4」，再计算并保存。右侧提供 XYZ / RX RY RZ 法兰点动，
这是实际运动，必须由现场人员操作。切换机械臂会清空四次采样。

四姿态同点法只确定工具尖端相对法兰的 **XYZ 平移**，不确定工具方向；
因此 `rx/ry/rz = 0`，工具轴与法兰轴同向，并非完整六自由度方向标定。
服务端检查姿态可观测性、最大 3 mm 拟合 RMS 和最大 0.5 m 工具长度；
四个采样来自服务端 GDK 真实法兰位姿，15 分钟有效，不接受客户端伪造采样。
拟合残差只是采样一致性指标，不代表机器人的绝对定位精度。

SQLite `tool_frames` 保存名称、机械臂、四个样本 JSON 和工具偏移 JSON；
`active_tool_frames` 保存左右臂各自当前选中的工具，均位于
`/data/g2_traditional/datas/robot_data.db`，使用原数据库锁及持久化流程。
新增表不删除现有关节、姿态、地图点位数据。正在使用的工具须先切回 `tool0` 才能删除。

「使用」仅切换工具，不产生运动。示教末端页的工具下拉框来自数据库，
不再提供虚构的 lobj0/robj0 等选项。XYZ 点动方向为基座方向，RX/RY/RZ
绕选中的 TCP 旋转，轨迹逐点换算回法兰后由现有 GDK 控制链执行。
为保持已有姿态变量兼容，示教页数值显示、保存和 runtime2 既有接口仍采用法兰位姿；
工具选择仅作用于新工具点动接口，不会隐式修改旧程序运动语义。

协议：请求 `/humanoid/tools/request`，响应 `/humanoid/tools/response`；
每个请求携带唯一 `time`，响应原样返回并含 `success/error`。

| cmd | 参数 | 作用 |
| --- | --- | --- |
| list | 无 | 返回 items / active |
| capture | side: left/right | 返回 sample（含 token、position 米、orientation xyzw） |
| save | name, side, tokens: 四个 token | 求解并持久化，重名拒绝 |
| use | name, side | 设置当前工具，不运动 |
| delete | name | 删除非默认、未使用工具 |
| current | side | 查询当前工具 TCP 位姿 |
| jog | name, side, offset: [x,y,z], rotation: [rx,ry,rz] | 相对点动，米/度，每次最多20mm/5度 |

点动检查急停，排队超过5秒拒绝，保留报文不执行。多台上位机不得同时控制机器人。
网页超时不自动重发运动；应先确认机器人实际状态。

离线独立测试（不导入 GDK，不连接机器人、不发送运动命令）：
```bash
cd /data/wxf/mbu0917
python3 test/services2/test_tool_solve.py
python3 test/services2/test_tool_reject.py
python3 test/services2/test_tool_transform.py
python3 test/services2/test_tool_database.py
python3 test/services2/test_tool_capture.py
python3 test/services2/test_tool_trajectory.py
```
仅查询的 MQTT 联调：启动 `g2.py` 后运行
`python3 test/services2/test_tool_mqtt_list.py`。
真实工具标定精度和点动需现场验收，不能用离线测试替代实机验证。

## 当前部署与运行数据（2026-12-07 更新）

现行服务入口是 `service2/g2.py`，独立服务包括 `apriltag.py`、`llm.py`、
`runtime2/run.py` 和 `web/` 静态网页。下文历史章节中的 `services/`、
`runtime/` 已淘汰，不应作为当前启动路径。主分支为 `main`，旧主分支为
`main_backup1207`。

代码位于 `/data/wxf/mbu0917`，现场运行数据独立保存在：

```text
/data/g2_traditional/
├── program/             用户 Python 程序及其配套资源
├── datas/
│   ├── robot_data.db    SQLite：关节、末端姿态、地图点位
│   ├── modbus.json      Modbus 设备与点位配置
│   └── s7.json          S7 设备与点位配置
└── images/              相机照片及 latest 图片
```

启动命令：`sudo bash /data/wxf/mbu0917/service2/run.sh start`。
脚本先执行 `service2/initialize_storage.py`，缺少目录时自动创建；缺少
Modbus/S7 配置时创建 `[]`，不默认配置外部设备；缺少数据库时创建带
`joints`、`positions`、`map_points` 表的空数据库。已有文件绝不由初始化覆盖。
仅需初始化数据时可单独运行该 Python 脚本，它不连接 GDK/MQTT。

`service2/config.json` 的 `paths.datas/images` 指向上述绝对路径。
用户程序默认目录为 `/data/g2_traditional/program`，可通过 `G2_PROGRAM_DIR`
覆盖。网页的新建、上传、编辑、读取、下载、删除都使用该程序目录。
打开程序仍复制到 `runtime2/main.py`，首行标明来源；运行和调试执行此副本。
数据库和照片不随 Git 推送；备份部署时需单独备份整个外置数据目录。
`data/` 中的 LLM 配置与密钥、`image/` 中的历史 LLM 标注、`detect/`、
服务日志并非本次指定迁移对象，仍保留原位置。

### runtime2 用户端编程接口

```python
from runtime2 import G2

with G2(broker="localhost", port=1883, timeout=120) as 机器人:
    角度 = 机器人.读取当前全身所有关节角()
    print(角度)
```

程序从命令行独立执行时，设置 `PYTHONPATH=/data/wxf/mbu0917`，例如：
`PYTHONPATH=/data/wxf/mbu0917 python3 /data/g2_traditional/program/example.py`。
网页运行器自动加入项目与用户程序的模块搜索路径。网页执行副本的 `__file__`
仍位于 `runtime2/main.py`，程序资源建议显式使用外置数据目录。

| 类别 | 接口及主要参数 |
|---|---|
| 关节变量运动 | `全身关节运动(关节变量, 角速度=None)`、`左手关节运动(左手关节变量, 角速度=None)`、`右手关节运动(右手关节变量, 角速度=None)` |
| 单轴 | `单关节变量运动(单关节变量, 角速度=None)`、`单关节运动(关节名称, 目标角度, 角速度=None)`、`单关节相对运动(关节名称, 递增量, 角速度=None)` |
| 位姿变量运动 | `左手坐标姿态运动(左手坐标姿态变量, 末端线速度=None, 末端角速度=None)`、右手同名对应接口 |
| 末端偏移 | `末端偏移量(左偏移量=None, 右偏移量=None)`；每侧字典包含 `position` 和 `rotation` 三分量 |
| 夹爪 | `夹爪(左夹爪=None, 右夹爪=None)`，位置范围 0–1，未传侧不执行 |
| 底盘相对运动 | `底盘相对运动(前后=0, 左右=0, 转角=0)`；不需要的分量可省略 |
| 带速度底盘运动 | `底盘相对运动带速度(前后, 左右, 转角, 线速度, 角速度)` |
| 底盘到点 | `底盘地图点运动(点位序号)`；参数转换为字符串后作为点位 name 发送，不自行加减序号 |
| 底盘异步 | `底盘到点运动不等待(点位序号)`，随后调用 `等待底盘运动结束()`；单实例只允许一个未等待的底盘任务 |
| 状态读取 | `读取当前全身所有关节角()`、`读取当前左手末端坐标姿态()`、`读取当前右手末端坐标姿态()` |
| 相机 | `头部全局相机拍照()`，照片保存到外置 `images`，返回服务提供的文件路径 |
| 语音 | `语音输出(文本内容)` |
| 工业同步 | `同步数据读取(变量名称)`、`同步数据写入(变量名称, 值)` |

运动和读取接口多数支持 `timeout` 覆盖等待时限。关节角/角速度为 rad、rad/s；
底盘相对位移为 mm、转角为度，带速度接口为 m/s、度/s；末端偏移位置为 m、
旋转为度。变量姿态的具体字段和单位遵循保存接口，不能把关节弧度直接当末端旋转角度。
普通运动等待服务完成结果；“不等待到点”仅等待下发确认，不表示底盘已到位。
`G2Error` 及其超时/发布失败异常应由用户程序处理，超时不等于实体机器人已经停止。
`with` 退出关闭 MQTT，不代替实体急停。完整介绍见 [runtime2/README.md](runtime2/README.md)。

上述示例只读取状态；运动、同步写入等接口须由现场人员确认安全后使用。

## 历史架构说明（旧目录仅供追溯）

面向 **agiBot-G2** 人形机器人的本地控制工程。系统将浏览器控制台、MQTT 消息总线和 Python 硬件控制服务连接起来，支持机器人运动、相机、SLAM/地图、点云、示教数据、运行时程序，以及 Modbus TCP / Siemens S7 工业设备交互。

> 该项目直接控制真实机器人与外部工业设备。请仅在具备场地安全措施、急停可用并确认设备连接正确后执行运动、导航或写入操作。

## 架构

```text
浏览器（web/，HTTP :8002）
  │  MQTT JSON（WebSocket :9001）
  ▼
MQTT Broker
  │  MQTT（localhost:1883）
  ▼
services/main.py
  ├─ agibot_gdk：机器人、相机、SLAM、雷达、末端执行器与底盘
  ├─ SQLite：示教数据、坐标点与本地点位
  ├─ Modbus TCP / Siemens S7：工业数据同步
  └─ runtime/：可在控制台查看、上传和调试的 Python 程序
```

- 后端是单一 Python 服务入口 `services/main.py`；它初始化 GDK、连接 MQTT、订阅控制主题，并启动相机、状态、Modbus 和 S7 后台发布/轮询任务。
- 前端是无构建步骤的静态 ES Module 应用，使用本地 Vue、Three.js、URDF Loader 和 Paho MQTT 库，不依赖 REST API。
- MQTT Broker 需要同时提供 TCP `1883` 与 WebSocket `9001` 监听端口。

## 功能

- **机器人控制**：关节、WBC、双臂/头部控制，末端位姿移动、夹爪和底盘导航。
- **示教与数据管理**：保存、查询、更新和删除关节、末端坐标与地图点位；数据存于 `datas/robot_data.db`。
- **感知与地图**：相机图像流、拍照、检测、机器人状态、激光点云、SLAM 建图和栅格地图。
- **运行时程序**：在 Web 控制台列出、读取、上传、删除、复制、运行和单步调试 `runtime/programs/` 的 Python 文件。
- **工业设备集成**：按 `datas/modbus.json` 周期读取/写入 Modbus TCP 寄存器，并支持 S7 数据交互。

## 目录结构

```text
.
├── datas/                 # Modbus/S7 配置、SQLite 数据库和数据转换说明
│   ├── modbus.json        # Modbus TCP 设备、寄存器、变量名与轮询周期
│   ├── robot_data.db      # 本地示教、坐标和地图点位数据库
│   └── s7.json_           # S7 配置样例（实际运行读取 s7.json）
├── runtime/               # 运行时 Python 程序及其入口/辅助接口
│   └── programs/          # 可通过 Web 控制台管理和调试的程序
├── services/              # Python 机器人控制服务
│   ├── main.py            # 唯一服务入口与 MQTT 消息路由
│   ├── common.py          # GDK/MQTT 初始化、主题和路径常量
│   ├── camera.py          # 相机数据流与控制
│   ├── joints.py          # 关节运动与示教数据
│   ├── positions.py       # 末端坐标点位控制
│   ├── status.py          # 状态与点云发布
│   ├── commands.py        # TTS、抓取、导航等高层命令
│   ├── map.py             # 地图与本地点位管理
│   ├── programs.py        # runtime 程序管理与调试
│   ├── modbus.py / s7.py  # 工业协议读写与轮询
│   └── run.sh             # 服务与 Web 静态站点启动脚本
├── test/                  # 服务相关测试
└── web/                   # 静态 Web 控制台
    ├── index.html         # 页面入口
    ├── js/                # Vue 组件、MQTT 客户端和 3D 查看器
    ├── meshes/            # URDF 与机器人网格资源
    └── readme.md          # Web 控制台的详细说明
```

## 前置条件

运行机器人服务前，请准备以下环境：

1. **Linux 与 Python 3**。
2. **agiBot GDK**：需要已安装 `agibot_gdk`，并可加载 GDK 环境脚本。默认启动脚本使用 `/home/agi/app/env.sh`。
3. **Python MQTT 客户端**：服务依赖 `paho-mqtt`（使用 Paho MQTT v2 回调 API）。GDK 及其他底层依赖的具体版本由机器人运行环境提供；本仓库未锁定 Python 依赖版本。
4. **MQTT Broker**：
   - TCP：`localhost:1883`，供 Python 服务连接；
   - WebSocket：`<Web 页面主机>:9001`，供浏览器连接。
5. **硬件与网络**：机器人 GDK/DDS 通信正常；如启用 Modbus/S7，请确保工业设备地址、端口和寄存器配置正确。

## 配置

### MQTT

服务端配置位于 `services/common.py`：

```python
MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_CLIENT_ID = "humanoid_server"
```

Web 控制台会连接 `location.hostname:9001`。因此远程访问控制台时，Broker 必须允许该主机通过 WebSocket `9001` 接入，且需要按实际网络环境配置访问控制与认证。

### Modbus 与 S7

- Modbus TCP 配置：`datas/modbus.json`。该文件定义设备 IP、端口、读写 holding register、变量名和轮询周期（`rate`）。修改前请确认设备映射，特别是 `write` 区域。
- S7：服务运行时读取 `datas/s7.json`；仓库当前提供 `datas/s7.json_` 作为样例。首次启用时，请根据现场 PLC 参数复制并调整：

```bash
cp datas/s7.json_ datas/s7.json
```

请勿将生产环境 PLC 地址、凭据或敏感工艺数据提交到版本库。

## 启动与停止

`services/run.sh` 会加载 GDK 环境、启动机器人服务，并在 `web/` 目录启动静态服务器。

```bash
cd services
chmod +x run.sh
./run.sh             # 启动机器人服务和 Web 控制台
./run.sh status      # 查看服务状态
./run.sh stop        # 停止服务
./run.sh restart     # 重启服务
```

启动成功后：

- Web 控制台：`http://<机器人主机地址>:8002/`
- 服务日志：`services/logs/humanoid_server.log`
- Web 日志：`services/logs/web_server.log`

> `run.sh` 会尝试加载 `/home/agi/app/env.sh`。若 GDK 安装在其他位置，请先调整脚本中的 `ENV_FILE` 与传入目录，或在启动前加载等效的 GDK 环境。

## MQTT 接口概览

所有消息均为 JSON。控制台与服务端使用以下核心主题：

| 领域 | 控制主题 | 服务端发布主题 |
| --- | --- | --- |
| 相机 | `/humanoid/camera/control` | `/humanoid/camera/data` |
| 关节与示教 | `/humanoid/joints/control`、`/humanoid/joints/save` | `/humanoid/joints/data` |
| 状态与点云 | `/humanoid/status/control` | `/humanoid/status/data`、`/humanoid/status/cloud` |
| 高层动作 | `/humanoid/commands/data` | `/humanoid/commands/done` |
| 地图与点位 | `/humanoid/map/control`、`/humanoid/map/db_control` | `/humanoid/map/points`、`/humanoid/map/info`、`/humanoid/map/grid`、`/humanoid/map/db_data` |
| 末端坐标 | `/humanoid/positions/control` | `/humanoid/positions/data` |
| 程序调试 | `/humanoid/programs/control` | `/humanoid/programs/step`、`/humanoid/programs/codes`、`/humanoid/programs/files` |
| Modbus / S7 | `/humanoid/modbus/control` | `/humanoid/modbus/data` |
| 同步变量 | `/humanoid/data/read`、`/humanoid/data/write` | `/humanoid/data/response` |

完整的消息分发与命令处理逻辑见 `services/main.py`，Web 控制台的具体交互及 MQTT 回调说明见 [`web/readme.md`](web/readme.md)。

## Web 控制台

控制台包含以下主要页面：

- **示教**：角度轴、末端坐标；
- **数据**：关节、坐标、地图点位、工业同步变量；
- **程序**：运行时 Python 文件的编辑、运行和调试；
- **地图**：扫图建图、点云与底盘控制；
- **相机**：RGB/深度/腕部相机采集与 YOLO 流程；
- **3D 视图**：通过 `web/meshes/model.urdf` 展示机器人模型，并实时同步关节状态。

控制台的登录仅是前端界面控制，不构成身份认证或操作授权。生产部署时，应在 MQTT Broker、网络边界和机器人安全系统中配置真实的认证、授权与安全联锁。

## 开发说明

- 前端直接由 Python 静态服务器提供，开发时请通过 `http://` 访问，不要使用 `file://` 打开 `web/index.html`，以避免浏览器阻止 ES Module 和资源加载。
- `services/main.py` 为唯一服务入口；不要并行启动旧的拆分服务，以免重复连接硬件或竞争 MQTT 客户端 ID。
- 长耗时的关节和高层动作通过单线程执行器排队执行，避免阻塞 MQTT 消息循环。
- 项目未提供 `requirements.txt`、`pyproject.toml`、容器定义或前端构建配置；依赖版本与 GDK 安装由目标机器人环境管理。

## 故障排查

| 现象 | 排查建议 |
| --- | --- |
| 服务无法连接 MQTT | 确认 Broker 已启动且 `localhost:1883` 可访问；检查端口、ACL 和客户端 ID 冲突。 |
| 页面无法连接 MQTT | 确认 Broker 已启用 WebSocket `9001`，并检查浏览器开发者工具中的网络错误和跨主机访问策略。 |
| 服务启动时 GDK 初始化失败 | 检查 `/home/agi/app/env.sh`、GDK 安装与机器人/DDS 连接状态。 |
| Modbus/S7 无数据或写入失败 | 核对 `datas/modbus.json` / `datas/s7.json` 的设备地址、端口、寄存器/DB 映射与现场网络连通性。 |
| 页面资源或模块加载失败 | 使用 `./run.sh` 启动的 HTTP 站点访问 `:8002`，不要直接打开本地 HTML 文件。 |

## 相关文档

- [`services/readme.md`](services/readme.md)：服务侧补充说明。
- [`web/readme.md`](web/readme.md)：Web 控制台架构、页面模块、资源与 MQTT 通信细节。
- [`services/SKILL.md`](services/SKILL.md)：服务开发约定。
- [`datas/convert_map_points_skill.md`](datas/convert_map_points_skill.md)：地图点位数据转换说明。
