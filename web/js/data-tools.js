import { toolRequest } from './tool-api.js';

export default {
    name: 'DataTools',
    props: { canManage: { type: Boolean, default: false } },
    data() {
        return { offlineTip: null, items: [], active: {}, selected: '', useSide: 'left', error: '', busy: false,
            dialog: false, name: '', side: 'left', samples: [null, null, null, null],
            step: 0.005, angle: 1, saved: false,
            axes: ['x', 'y', 'z', 'rx', 'ry', 'rz'], timer: null };
    },
    watch: { canManage(allowed) { if (!allowed) this.dialog = false; } },
    methods: {
        async refresh() {
            try { const data = await toolRequest('list'); this.items = data.items; this.active = data.active; }
            catch (error) { this.error = error.message; }
        },
        async action(task) {
            if (this.busy) return;
            this.busy = true; this.error = '';
            try { await task(); } catch (error) { this.error = error.message; }
            finally { this.busy = false; }
        },
        open() { this.dialog = true; this.name = ''; this.saved = false; this.samples = [null, null, null, null]; this.error = ''; },
        resetSamples() { this.saved = false; this.samples = [null, null, null, null]; },
        capture(index) {
            this.action(async () => { const result = await toolRequest('capture', { side: this.side }); this.samples[index] = result.sample; });
        },
        save() {
            this.action(async () => {
                await toolRequest('save', { name: this.name, side: this.side, tokens: this.samples.map(s => s.token) });
                this.saved = true; this.selected = this.name.trim(); await this.refresh();
            });
        },
        use() {
            this.action(async () => { await toolRequest('use', { name: this.selected, side: this.useSide }); await this.refresh(); });
        },
        remove() {
            if (!confirm(`删除工具坐标系 ${this.selected}？`)) return;
            this.action(async () => { await toolRequest('delete', { name: this.selected }); this.selected = ''; await this.refresh(); });
        },
        jog(axis, sign) {
            this.action(async () => {
                const offset = [0, 0, 0], rotation = [0, 0, 0];
                const index = this.axes.indexOf(axis);
                (index < 3 ? offset : rotation)[index % 3] = sign * (index < 3 ? this.step : this.angle);
                await toolRequest('jog', { side: this.side, name: 'tool0', offset, rotation });
            });
        },
        format(value) { return ['x','y','z','rx','ry','rz'].map(k => `${k}: ${Number(value[k]).toFixed(4)}`).join('  '); }
    },
    mounted() {
        fetch('./frecord_tcp.json', {cache: 'no-store'})
            .then(r => r.ok ? r.json() : null)
            .then(t => {
                if (t?.frame === 'screwdriver_tip' && t.parent === 'arm_r_end_link' &&
                    t.offset_mm?.length === 3 && t.offset_mm.every(Number.isFinite) &&
                    Number.isFinite(t.metrics?.rms_mm) && t.cycles?.length === 40) this.offlineTip = t;
            })
            .catch(() => { this.offlineTip = null; });
        this.refresh(); this.timer = setInterval(() => { if (!this.busy) this.refresh(); }, 5000); },
    beforeUnmount() { clearInterval(this.timer); },
    template: `
      <div class="panel djc-panel">
        <div class="djc-table-wrap">
          <table class="djc-table">
            <thead><tr><th>名称</th><th>机械臂</th><th>工具偏移（米 / 弧度）</th><th>四点采样</th><th>残差</th></tr></thead>
            <tbody><tr v-for="item in items" :key="item.name" @click="selected = item.name"
                :class="{'djc-row-selected': selected === item.name}">
              <td>{{item.name}}</td><td>{{item.side === 'both' ? '左右手通用' : item.side === 'left' ? '左手' : '右手'}}</td>
              <td>{{format(item.value)}}</td>
              <td><details v-if="item.samples.length"><summary>查看 4 个法兰姿态</summary><pre>{{JSON.stringify(item.samples, null, 2)}}</pre></details><span v-else>法兰原点</span></td>
              <td>{{Number(item.value.rms_mm || 0).toFixed(2)}} mm</td>
            </tr></tbody>
          </table>
          <p style="padding:12px">当前使用：左手 {{active.left || '—'}} / 右手 {{active.right || '—'}}。使用仅切换示教 TCP，不触发运动。</p>
          <section v-if="offlineTip" data-offline-tip style="margin:0 12px 12px;padding:12px 16px;border:1px solid #8cafbe;border-radius:8px;line-height:1.8">
            <strong>右手螺丝批 TCP · 离线估计</strong>
            <a href="./frecord_play.html" style="margin-left:16px;color:inherit;text-decoration:underline" target="_blank" rel="noopener">查看 40 段轨迹</a>
            <div>相对右臂法兰 (mm)　<span v-for="(n,i) in offlineTip.offset_mm" :key="i">{{'XYZ'[i]}} {{n.toFixed(2)}}　</span>接触点 RMS {{offlineTip.metrics.rms_mm.toFixed(2)}} mm</div>
            <div>仅供回放。工具 +Z 沿原法兰 +Y，绕法兰 X 旋转 −90°，实际轴向未独立标定。此项不参与示教控制。</div>
          </section>
          <p role="status" style="padding:12px">{{error}}</p>
        </div>
        <div class="djc-actionbar" style="display:flex;justify-content:flex-end;gap:8px;padding:12px">
          <label>使用机械臂 <select v-model="useSide" :disabled="busy"><option value="left">左手</option><option value="right">右手</option></select></label>
          <button class="nav-btn" :disabled="busy || !canManage" @click="open"><ui-icon name="plus"></ui-icon>新增</button>
          <button class="nav-btn" :disabled="busy || !canManage || !selected || selected === 'tool0'" @click="remove"><ui-icon name="trash"></ui-icon>删除</button>
          <button class="nav-btn" :disabled="busy || !canManage || !selected" @click="use"><ui-icon name="check"></ui-icon>使用</button>
        </div>
        <div v-if="dialog" class="save-overlay tool-editor-overlay">
          <section class="tool-editor" role="dialog" aria-modal="true" aria-labelledby="tool-editor-title">
            <header class="tool-editor-heading">
              <h3 id="tool-editor-title">新增工具坐标系 · 四点标定</h3>
              <span>尖端保持同一固定点，使用四种不同姿态；仅标定 TCP 平移，旋转量为 0。</span>
            </header>
            <div class="tool-editor-body">
            <div class="tool-editor-data">
            <div class="tool-editor-fields">
              <label>名称 <input v-model="name" maxlength="80" :disabled="busy || saved" placeholder="例如 gripper_tcp"></label>
              <label>机械臂 <select v-model="side" :disabled="busy || saved" @change="resetSamples"><option value="left">左手</option><option value="right">右手</option></select></label>
              <span>位置单位：米 · 姿态：四元数 xyzw</span>
            </div>
            <div class="tool-editor-table">
              <table class="djc-table">
                <thead><tr><th>采集点</th><th>状态</th><th v-for="key in ['X','Y','Z','QX','QY','QZ','QW']" :key="key">{{key}}</th></tr></thead>
                <tbody>
                  <tr v-for="(sample, index) in samples" :key="index">
                    <td>点 {{index + 1}}</td><td>{{sample ? '已采集' : '未采集'}}</td>
                    <td v-for="i in 3" :key="'p'+i">{{sample ? sample.position[i-1].toFixed(5) : '—'}}</td>
                    <td v-for="i in 4" :key="'q'+i">{{sample ? sample.orientation[i-1].toFixed(5) : '—'}}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            </div>
            <aside class="tool-editor-teach" aria-label="示教控制">
              <h4>{{side === 'left' ? '左手' : '右手'}}法兰点动</h4>
              <p>基座方向 · tool0</p>
              <label>步长 <input type="number" v-model.number="step" min="0.001" max="0.02" step="0.001" :disabled="busy"> 米</label>
              <label>旋转 <input type="number" v-model.number="angle" min="0.1" max="5" step="0.1" :disabled="busy"> 度</label>
              <div v-for="axis in axes" :key="axis" class="tool-editor-axis">
                <span>{{axis.toUpperCase()}}</span>
                <button class="nav-btn" :aria-label="axis + ' 减小'" :disabled="busy" @click="jog(axis, -1)"><ui-icon name="minus"></ui-icon></button>
                <button class="nav-btn" :aria-label="axis + ' 增加'" :disabled="busy" @click="jog(axis, 1)"><ui-icon name="plus"></ui-icon></button>
              </div>
            </aside>
            </div>
            <footer class="tool-editor-footer">
              <p role="status" class="tool-editor-status">{{error || (saved ? '已保存。点击关闭返回工具列表。' : '点动会真实移动机器人，请先确认周围安全。')}}</p>
              <div class="tool-editor-controls">
                <div class="tool-editor-row">
                  <button v-for="(sample, index) in samples" :key="index" class="nav-btn" :disabled="busy || saved" @click="capture(index)"><ui-icon name="crosshair"></ui-icon>捕捉点 {{index + 1}}</button>
                  <button class="nav-btn tool-editor-primary" :disabled="busy || saved || !name.trim() || samples.some(s => !s)" @click="save"><ui-icon name="save"></ui-icon>计算并保存</button>
                  <button class="nav-btn" :disabled="busy" @click="dialog = false"><ui-icon name="x"></ui-icon>关闭</button>
                </div>
              </div>
            </footer>
          </section>
        </div>
      </div>`
};
