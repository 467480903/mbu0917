import { mqttClient } from './mqtt-client.js';

export default {
    data() {
        return { graph: {nodes: [], edges: []}, revision: 0, selected: '', selectedEdge: -1,
            pendingLink: '', drag: null, dirty: false, loaded: false, busy: false,
            running: false, state: 'idle', active: '', message: '正在读取流程…', error: '',
            editor: null, pending: null, serial: 0, clock: Date.now(), lastStatus: 0 };
    },
    computed: {
        editable() { return this.loaded && !this.running && !this.busy && this.online; },
        online() { return this.clock && mqttClient.connected && Date.now() - this.lastStatus < 6500; },
        hasInit() { return this.graph.nodes.some(n => n.kind === 'init'); },
        size() { return {width: Math.max(1500, ...this.graph.nodes.map(n => n.x + 300)), height: Math.max(900, ...this.graph.nodes.map(n => n.y + 180))}; },
        stateText() { return ({idle:'就绪', running:'正在执行', waiting:'等待节点启动', stopping:'停止中（等待当前调用返回）', stopped:'已停止', error:'执行错误'})[this.state] || this.state; }
    },
    template: `
    <section class="flow-page">
      <div class="flow-layout">
        <aside class="flow-palette">
          <h3>功能节点</h3>
          <button :draggable="editable && !hasInit" :disabled="!editable || hasInit" @dragstart="paletteDrag($event, 'init')" @click="addNode('init')"><ui-icon name="data"/>全局初始化</button>
          <button :draggable="editable" :disabled="!editable" @dragstart="paletteDrag($event, 'block')" @click="addNode('block')"><ui-icon name="program"/>程序块</button>
          <p>拖入右侧画布，或点击添加。</p>
          <p>双击节点编辑 Python 代码；拖动标题移动节点。</p>
          <p>点击输出点，再点击下一节点的输入点连接。也可以拖拽输出点到输入点。</p>
          <p>全局初始化只能有一个，新会话先执行一次，其变量可供所有程序块使用。</p>
          <p>末尾进入等待；环形连线会循环执行，每轮间隔 200 毫秒。</p>
          <p>停止阻止后续代码，阻塞中的设备调用需等待返回。需要立即停止设备时使用顶部急停。</p>
        </aside>
        <div class="flow-viewport" ref="viewport" @dragover.prevent @drop.prevent="dropNode" @pointermove="moveNode" @pointerup="endDrag" @pointercancel="endDrag">
          <div class="flow-canvas" :style="{width:size.width+'px',height:size.height+'px'}" @click.self="selected='';selectedEdge=-1;pendingLink=''">
            <svg class="flow-wires" :width="size.width" :height="size.height" aria-label="节点连接线">
              <defs><marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#00499d"/></marker></defs>
              <g v-for="(edge,i) in graph.edges" :key="edge.from+edge.to" @click.stop="selectedEdge=i;selected=''">
                <line v-bind="line(edge)" class="flow-wire-hit"/>
                <line v-bind="line(edge)" :class="['flow-wire', {selected:selectedEdge===i}]" marker-end="url(#flow-arrow)"/>
              </g>
            </svg>
            <p v-if="!graph.nodes.length" class="flow-empty">从左侧拖入全局初始化和程序块，开始编排流程</p>
            <article v-for="node in graph.nodes" :key="node.id" :data-node="node.id" :class="['flow-node',{selected:selected===node.id,executing:active===node.id}]" :style="{left:node.x+'px',top:node.y+'px'}" @click.stop="selected=node.id;selectedEdge=-1" @dblclick.stop="editNode(node)">
              <button class="flow-port input" :aria-label="node.label+' 输入'" :disabled="!editable || node.kind==='init'" @click.stop="connectTo(node.id)" @pointerup.stop="connectTo(node.id)"></button>
              <header @pointerdown="beginDrag($event,node)"><ui-icon :name="node.kind==='init'?'data':'program'"/><strong>{{ node.label }}</strong></header>
              <div class="flow-node-meta">{{ node.id }} · {{node.kind==='init'?'全局初始化':'程序块'}}</div>
              <pre>{{preview(node)}}</pre>
              <button class="flow-node-run" :disabled="!canToggle(node)" @dblclick.stop @click.stop="toggleNode(node)"><ui-icon :name="running && active===node.id?'stop':'play'"/>{{ running && active===node.id ? '停止' : '启动' }}</button>
              <button class="flow-port output" :class="{linking:pendingLink===node.id}" :aria-label="node.label+' 输出'" :disabled="!editable" @pointerdown.stop="pendingLink=node.id" @click.stop="pendingLink=node.id"></button>
            </article>
          </div>
        </div>
      </div>
      <footer class="flow-toolbar">
        <div class="flow-feedback" aria-live="polite"><strong>{{online ? stateText : '连接中断或服务无响应'}}</strong> · {{dirty?'未保存 · ':''}}{{pendingLink?'请选择输入点 · ':''}}{{message}}<span v-if="error" role="alert">{{error}}</span></div>
        <button :disabled="!loaded || busy || running" @click="reload"><ui-icon name="refresh"/>重新读取</button>
        <button :disabled="!editable || !dirty" @click="save"><ui-icon name="save"/>保存流程</button>
        <button :disabled="!editable || (!selected && selectedEdge<0)" @click="removeSelected"><ui-icon name="trash"/>删除选中</button>
        <button :disabled="!running || busy" @click="stop"><ui-icon name="stop"/>停止流程</button>
      </footer>
      <div v-if="editor" class="flow-overlay" @keydown.esc="editor=null">
        <section class="flow-editor" role="dialog" aria-modal="true" aria-label="编辑节点">
          <header><h3>{{editor.kind==='init'?'全局初始化':'程序块'}}代码</h3><button @click="editor=null"><ui-icon name="x"/>关闭</button></header>
          <label>名称 <input v-model="editor.label" maxlength="80"/></label>
          <div class="flow-editor-hint">函数名：{{editor.id}}。直接写 Python 语句，无需 def；程序块共享初始化变量。</div>
          <textarea v-model="editor.code" aria-label="Python 代码" spellcheck="false" @keydown.tab.prevent="indentCode"></textarea>
          <footer><span>应用后还需保存流程。代码语法由服务端检查。</span><button :disabled="!editable" @click="applyEditor"><ui-icon name="save"/>应用修改</button></footer>
        </section>
      </div>
    </section>`,
    methods: {
        preview(node) { return node.code.split("\n").find(l=>l.trim()) || "双击编写代码"; },
        paletteDrag(event, kind) { event.dataTransfer.setData('text/flow-node',kind); },
        dropNode(event) {
            const kind=event.dataTransfer.getData('text/flow-node');
            const box=this.$refs.viewport.getBoundingClientRect();
            this.addNode(kind,event.clientX-box.left+this.$refs.viewport.scrollLeft,event.clientY-box.top+this.$refs.viewport.scrollTop);
        },
        addNode(kind,x=70+(this.graph.nodes.length%3)*320,y=70+Math.floor(this.graph.nodes.length/3)*220) {
            if(!this.editable || !['init','block'].includes(kind) || (kind==='init' && this.hasInit))return;
            const id='node_'+Date.now().toString(36)+'_'+(++this.serial);
            this.graph.nodes.push({id,kind,label:kind==='init'?'全局初始化':'程序块 '+(this.graph.nodes.filter(n=>n.kind==='block').length+1),code:kind==='init'?'# 全局变量示例\n计数 = 0\n':'# 编写本节点的 Python 语句\n',x:Math.max(20,Math.min(6000,x)),y:Math.max(20,Math.min(6000,y))});
            this.selected=id;this.dirty=true;
        },
        beginDrag(event,node) {
            if(!this.editable || event.button!==0)return;
            this.selected=node.id;this.drag={id:node.id,x:event.clientX,y:event.clientY,nx:node.x,ny:node.y};
            event.currentTarget.setPointerCapture(event.pointerId);
        },
        moveNode(event) {
            if(!this.drag)return;
            const n=this.graph.nodes.find(n=>n.id===this.drag.id);
            n.x=Math.max(20,Math.min(6000,this.drag.nx+event.clientX-this.drag.x));
            n.y=Math.max(20,Math.min(6000,this.drag.ny+event.clientY-this.drag.y));this.dirty=true;
        },
        endDrag() {this.drag=null;},
        connectTo(id) {
            if(!this.editable || !this.pendingLink || this.pendingLink===id)return;
            const from=this.pendingLink;this.pendingLink='';
            if(this.graph.nodes.find(n=>n.id===id)?.kind==='init')return;
            if(this.graph.edges.some(e=>e.from===from || e.to===id)){this.error='每个节点仅允许一个输入和一个输出，请先删除原连线';return;}
            this.graph.edges.push({from,to:id});this.dirty=true;this.error='';
        },
        line(edge) {const a=this.graph.nodes.find(n=>n.id===edge.from),b=this.graph.nodes.find(n=>n.id===edge.to);return {x1:a.x+240,y1:a.y+75,x2:b.x,y2:b.y+75};},
        editNode(node) {if(this.editable)this.editor={...node};},
        applyEditor() {
            if(!this.editor.label.trim()){this.error='节点名称不能为空';return;}
            const i=this.graph.nodes.findIndex(n=>n.id===this.editor.id);this.graph.nodes[i]={...this.editor};this.editor=null;this.dirty=true;
        },
        indentCode(event) {const t=event.target,a=t.selectionStart,b=t.selectionEnd;this.editor.code=this.editor.code.slice(0,a)+'    '+this.editor.code.slice(b);this.$nextTick(()=>{t.selectionStart=t.selectionEnd=a+4;});},
        removeSelected() {
            if(!this.editable)return;
            if(this.selectedEdge>=0)this.graph.edges.splice(this.selectedEdge,1);
            else if(this.selected && confirm('删除该节点及其连线？')) {this.graph.nodes=this.graph.nodes.filter(n=>n.id!==this.selected);this.graph.edges=this.graph.edges.filter(e=>e.from!==this.selected && e.to!==this.selected);}
            this.selected='';this.selectedEdge=-1;this.pendingLink='';this.dirty=true;
        },
        send(command,data={}) {
            if(!mqttClient.connected){this.error='MQTT 未连接';return;}
            this.error='';this.busy=true;
            const request_id='flow-'+Date.now()+'-'+Math.random();this.pending={command,request_id};
            mqttClient.publishRuntimeDebug(command,{...data,request_id});
            clearTimeout(this._requestTimer);this._requestTimer=setTimeout(()=>{this.busy=false;this.pending=null;this.error='请求超时，请读取状态确认；不会自动重发启动命令';},6000);
        },
        reload() {if(this.dirty && !confirm('放弃未保存修改，重新读取？'))return;this.send('flow_load');},
        save() {this.send('flow_save',{graph:this.graph,revision:this.revision});},
        canToggle(node) {return this.loaded && this.online && !this.busy && !this.dirty && (!this.running || this.state==='waiting' || this.active===node.id);},
        toggleNode(node) {
            if(!this.canToggle(node))return;
            if(this.running && this.active===node.id){this.stop();return;}
            if(!confirm('启动「'+node.label+'」及后续节点？新会话将先执行全局初始化。代码可能驱动机器人，请确认现场安全。'))return;
            this.send('flow_start',{node:node.id,revision:this.revision});
        },
        stop() {this.send('flow_stop');},
        onStatus(data) {
            if(!data?.command?.startsWith('flow_'))return;
            this.lastStatus=Date.now();
            if(data.request_id && data.request_id===this.pending?.request_id){
                clearTimeout(this._requestTimer);this.pending=null;this.busy=false;
                if(!data.success){this.error=data.error;return;}
                if(data.graph){this.graph=JSON.parse(JSON.stringify(data.graph));this.revision=data.revision;this.loaded=true;this.dirty=false;this.selected='';this.pendingLink='';}
                this.message=({flow_load:'流程已读取',flow_save:'流程已保存',flow_start:'启动请求已接受',flow_stop:'停止请求已接受'})[data.command]||'';
            }
            if(data.success===false){if(!data.request_id)this.error=data.error;return;}
            if(typeof data.running==='boolean')this.running=data.running;
            this.state=data.state;this.active=data.active||'';
            if(data.error)this.error=data.error;
        },
        beforeLeave(event) {if(this.dirty){event.preventDefault();event.returnValue='';}}
    },
    mounted() {
        mqttClient.addRuntimeStatusCallback(this.onStatus);
        window.addEventListener('beforeunload',this.beforeLeave);
        this._poll=setInterval(()=>{this.clock=Date.now();if(mqttClient.connected){if(!this.loaded && !this.busy)this.send('flow_load');else mqttClient.publishRuntimeDebug('flow_status');}},1000);
        if(mqttClient.connected)this.send('flow_load');
    },
    beforeUnmount() {mqttClient.removeRuntimeStatusCallback(this.onStatus);window.removeEventListener('beforeunload',this.beforeLeave);clearInterval(this._poll);clearTimeout(this._requestTimer);}
};
