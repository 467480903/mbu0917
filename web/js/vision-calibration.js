import VisionSampleImage from './vision-sample-image.js?v=20261208-joint-reference';
import { mqttClient } from './mqtt-client.js';

export default {
  components: { VisionSampleImage },
  name: 'VisionCalibration', emits: ['close'], props: { open: {type:Boolean,default:false} },
  watch: { open(value) { if(value) this.refresh(); } },
  data() { return { jointComparison:null, operationImage:null, operationTitle:'', imageSample:0, side:'right', session:'', samples:Array(5).fill(null), items:[], selected:'',
    busy:false, message:'开始前请固定头部与腰腿。每次底盘换位后，将同一工具点示教回同一位置和朝向。',
    error:false, nameDialog:false, calibrationName:'', prediction:null, expiresAt:0, now:Date.now(),
    speed:.01, pending:new Map(), callback:null, ticker:null, online:mqttClient.connected }; },
  computed: {
    ready() { return this.samples.every(Boolean); },
    canExecute() { return this.online && !this.busy && this.prediction && this.now<this.expiresAt; },
    matching() { return this.items.filter(x=>x.side===this.side); },
    remaining() { return Math.max(0,Math.ceil((this.expiresAt-this.now)/1000)); }
  },
  mounted() {
    this.callback = data => {
      const pending=this.pending.get(data.time); if (!pending) return;
      clearTimeout(pending.timer); this.pending.delete(data.time);
      if(data.success) pending.resolve(data); else { const error=new Error(data.error||'操作失败'); error.diagnostic=data.diagnostic; error.jointComparison=data.joint_comparison; pending.reject(error); }
    };
    mqttClient.visionCalibrationCallbacks.push(this.callback);
    this.ticker=setInterval(()=>{this.now=Date.now(); this.online=mqttClient.connected; if(!this.online) this.prediction=null;},500);
    if(this.open) this.refresh();
  },
  beforeUnmount() {
    clearInterval(this.ticker);
    mqttClient.visionCalibrationCallbacks=mqttClient.visionCalibrationCallbacks.filter(x=>x!==this.callback);
    this.pending.forEach(p=>{clearTimeout(p.timer);p.reject(new Error('标定窗口已关闭'));});
  },
  methods: {
    request(cmd,data={}) {
      if(!mqttClient.connected) return Promise.reject(new Error('MQTT 未连接'));
      if(['start','sample','save','test','execute'].includes(cmd)) {this.jointComparison=null;this.operationImage=null;this.operationTitle='';}
      const time='vision-'+Date.now()+'-'+Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(16)).join('-');
      return new Promise((resolve,reject)=>{
        const timer=setTimeout(()=>{this.pending.delete(time);reject(new Error('响应超时，请检查服务；运动请求不要重复发送'));},cmd==='execute'?180000:45000);
        this.pending.set(time,{resolve,reject,timer});
        mqttClient.publishToTopic('/humanoid/vision/calibration/request',{...data,side:this.side,cmd,time});
      });
    },
    async action(fn) {
      if(this.busy) return;
      this.busy=true;this.error=false;
      try { await fn(); } catch(error) {this.error=true;this.message=error.message;this.jointComparison=error.jointComparison||null;if(this.jointComparison)this.$nextTick(()=>this.$refs.jointResult?.scrollIntoView({block:"start",behavior:"smooth"}));this.prediction=null;if(error.diagnostic){this.operationImage=error.diagnostic;this.operationTitle='本次操作失败 · 头部 RGB 图片';this.$nextTick(()=>this.$refs.operationResult?.scrollIntoView({block:'start',behavior:'smooth'}));}} finally {this.busy=false;}
    },
    refresh() { return this.action(async()=>{const r=await this.request('list');this.items=r.items;}); },
    changeSide() { this.session='';this.samples=Array(5).fill(null);this.selected='';this.prediction=null;this.message='机械臂已切换，请重新开始标定或选择对应文件。'; },
    begin() { return this.action(async()=>{this.prediction=null;const r=await this.request('start');this.session=r.session;this.samples=Array(5).fill(null);this.message='已记录头部与腰腿角度。请示教到目标，停稳后点击第一次采样。';}); },
    sample(index) { return this.action(async()=>{this.prediction=null;this.message='正在拍摄两帧并读取手部、关节和双码姿态…';const r=await this.request('sample',{session:this.session,index});this.samples[index]=r.sample;this.imageSample=index;this.$nextTick(()=>this.$refs.sampleResults?.scrollIntoView({block:'start',behavior:'smooth'}));this.message=`第 ${index+1} 次采样完成。换底盘位置后，重新示教到同一目标，再采下一组。`;}); },
    save() { return this.action(async()=>{const r=await this.request('save',{session:this.session,name:this.calibrationName});this.selected=r.name;this.nameDialog=false;this.message='标定已计算并保存：'+r.name+'；最大平移残差 '+Math.max(...Object.values(r.errors).map(x=>x.max_mm)).toFixed(2)+' mm';this.items=(await this.request('list')).items;}); },
    test() { return this.action(async()=>{this.prediction=null;this.message='正在重新拍照，计算目标坐标（不运动）…';const r=await this.request('test',{name:this.selected});this.operationImage=r.observation;this.operationTitle='本次测试 · 头部 RGB 标注图';this.$nextTick(()=>this.$refs.operationResult?.scrollIntoView({block:'start',behavior:'smooth'}));this.prediction=r;this.expiresAt=Date.now()+r.expires_seconds*1000;this.message='测试完成。以下为基座系法兰目标；请核对后执行。';}); },
    execute() { return this.action(async()=>{const p=this.prediction;this.prediction=null;this.message='执行前重新核对场景，随后运动并等待到位反馈…';const r=await this.request('execute',{name:this.selected,token:p.token,speed:Number(this.speed)});this.message=`执行完成，反馈误差 ${r.arrival_mm.toFixed(2)} mm / ${r.arrival_deg.toFixed(2)}°`;}); },
    format(values,digits=2) { return values.map(x=>Number(x).toFixed(digits)).join(' / '); }
  },
  template: `
  <Teleport to="body"><div v-if="open" class="vision-overlay"><section class="vision-dialog" role="dialog" aria-modal="true" aria-label="双 AprilTag 五次标定">
    <header><h2>双 AprilTag · 五次标定</h2><span>左 ID 3 · 右 ID 4 · 黑框 97 mm</span></header>
    <div class="vision-content">
      <div class="vision-controls"><label>标定手臂 <select aria-label="标定手臂" v-model="side" @change="changeSide" :disabled="busy"><option value="left">左手</option><option value="right">右手</option></select></label>
        <span>头部彩色相机 · 真实内外参 · 基座系 / 法兰位姿</span><strong v-if="!online">MQTT 已断开</strong></div>
      <p>两码固定在工作台。五次都将同一工具点示教到同一位置和朝向，采样时停稳底盘和手臂，并保持头部、腰腿角度不变。</p>
      <table><thead><tr><th>采样</th><th>状态</th><th>头部 3 轴（°）</th><th>法兰 XYZ（mm）</th><th>法兰 RX / RY / RZ</th><th>码 3 / 4 深度（m）</th></tr></thead>
      <tbody><tr v-for="(sample,index) in samples" :key="index"><td>第 {{index+1}} 次</td><td>{{sample?'已采集':'待采集'}}</td><td>{{sample?format(sample.head_deg):'—'}}</td>
        <td>{{sample?format(sample.flange.map(row=>row[3]).slice(0,3).map(x=>x*1000)):'—'}}</td>
        <td>{{sample?format(sample.flange_pose.rxyz_deg):'—'}}</td>
        <td>{{sample?format([sample.tags['3'].depth_m,sample.tags['4'].depth_m],3):'—'}}</td></tr></tbody></table>
      <p class="vision-note">深度为标签 PnP 计算的光轴深度；每次保存两帧原图、角点及状态。采样不会自动移动机器人。关闭窗口保留当前采样，可切换示教/底盘页面调整后再打开。</p>
      <section v-if="samples.some(Boolean)" ref="sampleResults" class="vision-sample-results" aria-label="采样图片结果">
        <div class="vision-sample-tabs"><strong>查看采样图片</strong><button v-for="(s,i) in samples" :key="i" @click="imageSample=i" :disabled="!s" :aria-pressed="imageSample===i">第 {{i+1}} 次图片</button></div>
        <VisionSampleImage v-if="samples[imageSample]" :sample="samples[imageSample]" :index="imageSample" />
      </section>
      <section v-if="operationImage" ref="operationResult" class="vision-sample-results"><VisionSampleImage :sample="operationImage" :title="operationTitle" /></section>
      <div class="vision-controls"><label>已保存标定 <select aria-label="已保存标定" v-model="selected" @change="prediction=null" :disabled="busy"><option value="">请选择</option><option v-for="item in matching" :key="item.name" :value="item.name">{{item.name}}</option></select></label>
        <label>执行速度（m/s）<input aria-label="执行速度" type="number" min="0.001" max="0.03" step="0.001" v-model.number="speed" :disabled="busy"></label></div>
      <div v-if="prediction" class="vision-result"><strong>预测目标 · {{side==='left'?'左手':'右手'}}法兰（base_link）</strong>
        <p>XYZ（mm）：{{format(prediction.target.xyz_mm)}}<br>RX / RY / RZ（°）：{{format(prediction.target.rxyz_deg)}}</p>
        <p>两码预测差：{{prediction.quality.pair_mm.toFixed(2)}} mm / {{prediction.quality.pair_deg.toFixed(2)}}° · {{remaining?remaining+' 秒内有效':'已过期，请重新测试'}}</p>
      </div>
      <section v-if="jointComparison" ref="jointResult" class="vision-sample-results">
        <h3>恢复标定姿态 · 头部 / 腰腿关节角度</h3>
        <p>单位：度（°）。目标为本次检查的参考姿态；差值 = 当前 − 目标。允许偏差 ±{{jointComparison.tolerance_deg.toFixed(3)}}°。仅显示数值，不自动运动。</p>
        <table><thead><tr><th>关节</th><th>目标角度（°）</th><th>当前角度（°）</th><th>差值（°）</th><th>状态</th></tr></thead>
        <tbody><tr v-for="row in jointComparison.rows" :key="row.joint" :style="row.exceeded ? {color:'#c62828',fontWeight:'bold'} : {}">
          <td>{{row.joint.includes('head')?'头部':'腰腿'}} {{row.joint.split('joint')[1]}} · {{row.joint}}</td>
          <td>{{row.reference_deg.toFixed(3)}}</td><td>{{row.current_deg==null?'无数据':row.current_deg.toFixed(3)}}</td>
          <td>{{row.delta_deg==null?'—':row.delta_deg.toFixed(3)}}</td><td>{{row.exceeded?'超差':'正常'}}</td>
        </tr></tbody></table>
      </section>
      <p class="vision-status" :class="{error}" role="status">{{message}}</p>
    </div>
    <footer><button @click="begin" :disabled="busy||!online">开始标定</button>
      <button v-for="(s,i) in samples" :key="i" @click="sample(i)" :disabled="busy||!online||!session">{{['第一次','第二次','第三次','第四次','第五次'][i]}}采样</button>
      <button @click="nameDialog=true" :disabled="busy||!ready">计算并保存</button><button @click="refresh" :disabled="busy">刷新标定列表</button>
      <button @click="test" :disabled="busy||!selected||!online">测试标定结果</button><button class="vision-execute" @click="execute" :disabled="!canExecute">执行输出坐标</button>
      <button @click="$emit('close')" :disabled="busy">关闭</button></footer>
    <div v-if="nameDialog" class="vision-name"><section role="dialog" aria-label="保存标定名称"><h3>输入标定名称</h3><input aria-label="标定名称" maxlength="60" v-model="calibrationName" :disabled="busy"><p>保存五次样本和标定参数，同名文件不会覆盖。</p>
      <p v-if="error" role="alert">{{message}}</p><footer><button @click="save" :disabled="busy||!calibrationName.trim()">计算并保存文件</button><button @click="nameDialog=false" :disabled="busy">取消</button></footer></section></div>
  </section></div></Teleport>`
};
