// 纯说明组件：不发送 MQTT，不执行示例代码。
const entries = [
    ['连接', 'G2(timeout=120)', '创建机器人连接。timeout 单位为秒，是反馈等待上限，不是固定延时。直接运行时需先加入工程路径。', 'import sys\nsys.path.insert(0, "/data/wxf/mbu0917")\nfrom runtime2 import G2\n机器人 = G2(timeout=300)'],
    ['连接', 'close()', '结束 MQTT 连接，不是急停，也不会自动停止已经下发的运动。放在程序最后。', '机器人.close()'],
    ['夹爪', '左夹爪原始位置(位置, timeout=None)', '位置范围 -0.75～0，使用 GDK 原始位置。-0.75 为张开目标，-0.04 为接近闭合目标。等待服务完成反馈。不要与 0～1 开度混用。', '机器人.左夹爪原始位置(-0.75)\n机器人.左夹爪原始位置(-0.04)'],
    ['夹爪', '夹爪(左夹爪=None, 右夹爪=None, timeout=None)', '开度范围 0～1：0 闭合、1 张开；不是原始关节位置。未指定的一侧不执行。两侧同时指定时统一等待完成。', '机器人.夹爪(左夹爪=1.0)\n机器人.夹爪(左夹爪=0.0, 右夹爪=0.0)'],
    ['末端姿态', '左手坐标姿态运动(左手坐标姿态变量, 末端线速度=None, 末端角速度=None, timeout=None)', '变量必须是数据库中已保存的左手坐标姿态。线速度单位 m/s，支持 0.001～0.15；0.005 表示 5 mm/s。当前后端未使用末端角速度参数，暂勿依赖该参数调速。', '机器人.左手坐标姿态运动("L1", 末端线速度=0.02)\n机器人.左手坐标姿态运动("L6", 末端线速度=0.005)'],
    ['末端姿态', '右手坐标姿态运动(右手坐标姿态变量, 末端线速度=None, 末端角速度=None, timeout=None)', '使用数据库中右手坐标姿态名称；线速度单位 m/s，范围 0.001～0.15。请使用唯一名称。末端角速度参数当前未接入后端。', '机器人.右手坐标姿态运动("R1", 末端线速度=0.02)'],
    ['末端姿态', '末端偏移量(左偏移量=None, 右偏移量=None, timeout=None)', 'position 为基座方向 XYZ 增量，单位米；rotation 为旋转增量，单位度，不是四元数。两侧同时填写时依次执行，并非同时运动。', '机器人.末端偏移量(左偏移量={"position": [0, 0, 0.01], "rotation": [0, 0, 0]})'],
    ['关节', '全身关节运动(关节变量, 角速度=None, timeout=None)', '调用已保存的全身关节变量；角速度单位 rad/s。', '机器人.全身关节运动("A1", 角速度=0.1)'],
    ['关节', '左手关节运动(左手关节变量, 角速度=None, timeout=None)', '调用已保存的左臂关节变量；角速度单位 rad/s。不是末端坐标运动。', '机器人.左手关节运动("JL1", 角速度=0.1)'],
    ['关节', '右手关节运动(右手关节变量, 角速度=None, timeout=None)', '调用已保存的右臂关节变量；角速度单位 rad/s。', '机器人.右手关节运动("JR1", 角速度=0.1)'],
    ['关节', '单关节变量运动(单关节变量, 角速度=None, timeout=None)', '调用数据库中的单关节变量，包含关节名称和目标角度。', '机器人.单关节变量运动("S1", 角速度=0.1)'],
    ['关节', '单关节运动(关节名称, 目标角度, 角速度=None, timeout=None)', '目标角度为绝对角度，单位 rad；角速度单位 rad/s。关节名称需与本机实际轴名一致。', '机器人.单关节运动("idx11_head_joint1", 目标角度=0.05, 角速度=0.1)'],
    ['关节', '单关节相对运动(关节名称, 递增量, 角速度=None, timeout=None)', '在当前角度上增加递增量，单位 rad；负数为反向。', '机器人.单关节相对运动("idx11_head_joint1", 递增量=0.02, 角速度=0.1)'],
    ['底盘', '底盘相对运动(前后=0, 左右=0, 转角=0, timeout=None)', '前后、左右单位毫米，转角单位度；正值对应前、左、左转。未传参数默认为 0。等待运动完成反馈。', '机器人.底盘相对运动(前后=100)\n机器人.底盘相对运动(转角=5)'],
    ['底盘', '底盘地图点运动(点位序号, timeout=None)', '传入已经存在的地图点位名称或标识，内部作为字符串查找；不要自行对序号加减 1。等待导航完成反馈。', '机器人.底盘地图点运动("P1")'],
    ['底盘', '底盘到点运动不等待(点位序号, timeout=None)', '收到启动反馈后返回，上肢可继续执行；随后必须调用等待底盘运动结束。已有未等待的导航时不能再次调用。并行动作前需确认空间安全。', '机器人.底盘到点运动不等待("P1")\n机器人.左手坐标姿态运动("L1", 末端线速度=0.02)\n机器人.等待底盘运动结束()'],
    ['底盘', '等待底盘运动结束(timeout=None)', '等待此前“不等待”方式启动的导航任务结束；没有待等待任务时会报错。timeout 单位秒。', '机器人.等待底盘运动结束(timeout=300)'],
    ['底盘', '底盘相对运动带速度(前后, 左右, 转角, 线速度, 角速度, timeout=None)', '位移单位毫米，转角单位度；线速度单位 m/s，角速度单位度/s。所有运动参数均需填写。', '机器人.底盘相对运动带速度(前后=100, 左右=0, 转角=0, 线速度=0.05, 角速度=5)'],
    ['读取', '读取坐标姿态变量(timeout=None)', '返回数据库姿态列表，每项含 type、name、value。当前手臂六字段中的 rx/ry/rz 是四元数 xyz 分量，不是欧拉角；腰部字段含义不同。', '姿态变量 = 机器人.读取坐标姿态变量()'],
    ['读取', '读取当前全身所有关节角(timeout=None)', '读取当前关节状态，不触发运动。', '关节角 = 机器人.读取当前全身所有关节角()'],
    ['读取', '读取当前左手末端坐标姿态(timeout=None)', '返回 position（米）和 orientation（完整四元数 xyzw），不触发运动。', '左手姿态 = 机器人.读取当前左手末端坐标姿态()'],
    ['读取', '读取当前右手末端坐标姿态(timeout=None)', '返回 position（米）和 orientation（完整四元数 xyzw），不触发运动。', '右手姿态 = 机器人.读取当前右手末端坐标姿态()'],
    ['其他', '语音输出(文本内容)', '发送语音文本并等待服务响应。', '机器人.语音输出("动作开始")'],
    ['其他', '头部全局相机拍照(timeout=None)', '使用头部彩色相机拍照，返回照片路径或服务结果。', '照片路径 = 机器人.头部全局相机拍照()'],
    ['其他', '同步数据读取(变量名称, timeout=None)', '读取已配置的 Modbus/S7 同步变量。', '值 = 机器人.同步数据读取("m1")'],
    ['其他', '同步数据写入(变量名称, 值, timeout=None)', '写入已配置的同步变量，可能影响外部设备；请先确认变量用途。', '机器人.同步数据写入("m1", 1)'],
];

export default {
    name: 'ProgramHelp',
    emits: ['close'],
    data() { return { query: '', entries }; },
    computed: {
        filtered() {
            const query = this.query.trim().toLowerCase();
            return this.entries.filter(entry => entry.join(' ').toLowerCase().includes(query));
        }
    },
    mounted() { this.$refs.search.focus(); },
    template: `
    <div class="save-overlay">
        <section class="save-dialog program-help" role="dialog" aria-modal="true" aria-labelledby="program-help-title">
            <h6 id="program-help-title" class="pv-dialog-title">函数说明 · runtime2.G2</h6>
            <p>示例仅供阅读，不会执行。变量名区分大小写，需提前保存。运动调用通常等待服务完成反馈后再执行下一行。</p>
            <label class="program-help-search">查找函数 <input ref="search" v-model="query" placeholder="输入函数名、夹爪、速度等关键词"></label>
            <div class="program-help-content" tabindex="0" aria-label="函数使用说明">
                <p>执行前确认现场安全；等待超时不等于设备已停止。新增接口及后端参数修改需重启 G2 服务才能生效。</p>
                <article v-for="entry in filtered" :key="entry[1]">
                    <small>{{entry[0]}}</small>
                    <h4>{{entry[1]}}</h4>
                    <p>{{entry[2]}}</p>
                    <pre><code>{{entry[3]}}</code></pre>
                </article>
                <p v-if="!filtered.length">没有匹配的函数，请更换关键词。</p>
            </div>
            <div class="dialog-btn-bar" style="justify-content:flex-end">
                <button class="nav-btn" @click="$emit('close')"><ui-icon name="x"></ui-icon>关闭</button>
            </div>
        </section>
    </div>`
};
