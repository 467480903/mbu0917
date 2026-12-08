export default {
  name: 'VisionSampleImage',
  props: { sample: {type:Object,required:true}, index: {type:Number,default:0}, title: {type:String,default:''} },
  data() { return { frameIndex: 0 }; },
  computed: {
    frame() { return this.sample.frames?.[this.frameIndex]; },
    width() { return 640; },
    height() { return (this.frame?.resolution?.[1] || 400)*640/(this.frame?.resolution?.[0] || 640); },
    tags() { return ['3','4'].filter(id=>this.frame?.tags?.[id]?.corners && this.frame?.tags?.[id]?.center).map(id=>({id,...this.frame.tags[id]})); }
  },
  watch: { sample() { this.frameIndex=0; } },
  methods: {
    points(values) { return values.map(p=>p.join(',')).join(' '); },
    numbers(values, precision=1) { return (values||[]).map(v=>Number(v).toFixed(precision)).join(' / '); },
    color(axis) { return ['#ff3030','#00cf59','#1689ff'][axis]; }
  },
  template: `
  <section class="vision-sample-image" :aria-label="title || ('第 '+(index+1)+' 次采样图片结果')">
    <div class="vision-image-toolbar"><strong>{{title || ('第 '+(index+1)+' 次 · 头部 RGB 标注图')}}</strong>
      <span><button v-for="(f,i) in sample.frames" :key="f.file" @click="frameIndex=i" :aria-pressed="frameIndex===i">第 {{i+1}} 帧</button></span>
    </div>
    <svg v-if="frame?.rgb_image" :viewBox="'0 0 '+width+' '+(height+132)" role="img" :aria-label="'第 '+(index+1)+' 次 RGB：ID 3、4 角点、XYZ 轴及位置旋转值'" xmlns="http://www.w3.org/2000/svg">
      <g :transform="'scale('+(640/(frame.resolution?.[0] || 640))+')'">
      <image :href="'data:image/jpeg;base64,'+frame.rgb_image" :width="frame.resolution[0]" :height="frame.resolution[1]" />
      <g v-for="tag in tags" :key="tag.id">
        <polygon :points="points(tag.corners)" fill="none" stroke="#ffe600" stroke-width="1.5" />
        <circle v-for="(p,i) in tag.corners" :key="i" :cx="p[0]" :cy="p[1]" r="2.5" fill="#ffe600" />
        <text :x="tag.center[0]" :y="Math.min(...tag.corners.map(p=>p[1]))-24" text-anchor="middle" fill="#ffe600" stroke="#111" stroke-width="2.5" paint-order="stroke" font-size="15" font-weight="bold">ID {{tag.id}}</text>
        <g v-if="tag.axes_pixels" v-for="(axis,i) in ['X','Y','Z']" :key="axis">
          <line :x1="tag.axes_pixels[0][0]" :y1="tag.axes_pixels[0][1]" :x2="tag.axes_pixels[i+1][0]" :y2="tag.axes_pixels[i+1][1]" stroke="#111" stroke-width="4.5" />
          <line :x1="tag.axes_pixels[0][0]" :y1="tag.axes_pixels[0][1]" :x2="tag.axes_pixels[i+1][0]" :y2="tag.axes_pixels[i+1][1]" :stroke="color(i)" stroke-width="2.5" />
          <text :x="tag.axes_pixels[i+1][0]+4" :y="tag.axes_pixels[i+1][1]-4" :fill="color(i)" stroke="#111" stroke-width="2.5" paint-order="stroke" font-size="14" font-weight="bold">{{axis}}</text>
        </g>
      </g>
      </g>
      <rect x="0" :y="height" :width="width" height="132" fill="#f4f8fd" />
      <g v-for="(tag,i) in tags" :key="tag.id" :transform="'translate('+(12+i*width/2)+','+(height+22)+')'" fill="#132d4e" font-size="12">
        <text y="0" font-size="14" font-weight="bold" fill="#0051ad">ID {{tag.id}} · CAMERA FRAME</text>
        <text y="23">XYZ (mm): {{numbers(tag.xyz_mm)}}</text>
        <text y="45">RX / RY / RZ (deg): {{numbers(tag.rxyz_deg)}}</text>
        <text y="67">Center u / v (px): {{numbers(tag.center)}}</text>
        <text y="89">Reprojection: {{Number(tag.reprojection_px).toFixed(3)}} px</text>
      </g>
    </svg>
    <p v-else>此历史样本未包含 RGB 图像，请重新采样以显示标注图。</p>
    <p v-if="sample.error" class="vision-status error" role="alert">{{sample.error}}</p>
    <p v-if="frame?.rgb_image && !tags.length">本帧未获得有效双码位姿，显示拍摄原图。</p>
    <p class="vision-image-caption">{{frame?.file}} · <b class="axis-x">X 红</b> / <b class="axis-y">Y 绿</b> / <b class="axis-z">Z 蓝</b>（标签局部正轴，轴长 48.5 mm）</p>
    <p class="vision-image-caption">数值为该帧标签在相机光学坐标系下的位置与旋转：XYZ 单位 mm，RX/RY/RZ 单位 °，R = Rz·Ry·Rx；相机 X 向右、Y 向下、Z 向前。与上表的基座系法兰坐标不同。</p>
  </section>`
};
