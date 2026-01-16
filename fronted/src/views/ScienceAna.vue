

<template>
  <div class="min-h-screen flex flex-col bg-gray-50 text-gray-800">
    <!-- Header / Filters -->
    <header class="bg-white shadow-sm sticky top-0 z-10">
      <div class="mx-auto px-4 py-4 flex items-center justify-between">

      </div>
    </header>

    <!-- Main -->
    <main class="flex-grow mx-auto px-4 py-6 w-full">
      <!-- Overview -->
      <section class="mb-8">
        <h2 class="text-xl font-bold mb-4">分析总览</h2>
        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
          <StatCard title="分析城市数" :value="overview.cityCount" icon="fa-map-marker-alt" tone="primary" />
          <StatCard title="景点总数" :value="overview.sightCount" icon="fa-landmark" tone="secondary" />
          <StatCard title="评论总量" :value="overview.reviewCount" icon="fa-comment-dots" tone="warning" />
          <StatCard title="平均评分" :value="overview.avgRating" icon="fa-star" tone="success" />
          <StatCard title="热点景点数量" :value="overview.hotspotCount" icon="fa-fire" tone="danger" />
        </div>
      </section>

      <!-- City level -->
      <section class="mb-8">
        <h2 class="text-xl font-bold mb-4">城市层面分析</h2>
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <ChartCard title="各城市景点数量对比" :loading="loading.cityAttractions" @refresh="loadCityAttractions">
            <EChart :option="charts.cityAttractions" height="350px" />
          </ChartCard>

          <ChartCard title="城市平均评分雷达图" :loading="loading.cityRadar" @refresh="loadCityRadar">
            <EChart :option="charts.cityRadar" height="350px" />
          </ChartCard>

          <ChartCard title="评论量热度分布图" :loading="loading.cityHeatmap" @refresh="loadCityHeatmap">
            <EChart :option="charts.cityHeatmap" height="350px" />
          </ChartCard>
        </div>
      </section>

      <!-- Sight level -->
      <section class="mb-8">
        <h2 class="text-xl font-bold mb-4">景点层面热点分析</h2>
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <ChartCard title="景点评分—评论量散点图" :loading="loading.ratingReviewScatter" @refresh="loadRatingReviewScatter">
            <EChart :option="charts.ratingReviewScatter" height="350px" />
          </ChartCard>

          <ChartCard title="热门景点TOP10排行榜" :loading="loading.topAttractions" @refresh="loadTopAttractions">
            <EChart :option="charts.topAttractions" height="350px" />
          </ChartCard>

          <ChartCard title="性价比分析图" :loading="loading.valueForMoney" @refresh="loadValueForMoney">
            <EChart :option="charts.valueForMoney" height="350px" />
          </ChartCard>
        </div>
      </section>

      <!-- Text analysis -->
      <section class="mb-8">
        <h2 class="text-xl font-bold mb-4">评论文本分析</h2>
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <ChartCard title="高频关键词词云" :loading="loading.wordCloud" @refresh="loadWordCloud">
            <EChart :option="charts.wordCloud" height="400px" />
          </ChartCard>

          <ChartCard title="正负情感占比饼图" :loading="loading.sentimentPie" @refresh="loadSentimentPie">
            <EChart :option="charts.sentimentPie" height="350px" />
          </ChartCard>

          <ChartCard title="情感差异对比图" :loading="loading.sentimentComparison" @refresh="loadSentimentComparison">
            <EChart :option="charts.sentimentComparison" height="350px" />
          </ChartCard>
        </div>
      </section>

      <!-- Conclusion (keep as simple blocks for now) -->
      <section>
        <h2 class="text-xl font-bold mb-4">分析结论与对比</h2>
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div class="bg-white rounded-xl shadow-card p-5">
            <h3 class="font-semibold mb-4">典型热点景点画像</h3>
            <div class="text-sm text-gray-600 leading-6">
              <p>这里建议后端给出“高评分高评论 / 高评论低评分 / 低评论高评分”三类分组，并返回代表景点与标签。</p>
              <p class="mt-2">前端展示可以复用你在“评论页”右侧详情卡片的样式：封面图 + 评分 + 评论数 + 价格 + 标签。</p>
            </div>
          </div>

          <div class="bg-white rounded-xl shadow-card p-5">
            <h3 class="font-semibold mb-4">分析发现与总结</h3>
            <ul class="text-sm text-gray-600 leading-6 list-disc pl-5 space-y-2">
              <li>核心发现：热门景点的评论集中度、评分分布、价格分布。</li>
              <li>趋势分析：按时间筛选看热度/情感变化。</li>
              <li>建议与对策：针对争议景点、潜力景点给运营建议。</li>
            </ul>
          </div>
        </div>
      </section>
    </main>

    <!-- Footer -->
    <footer class="bg-white border-t border-gray-200 py-6">
      <div class="mx-auto px-4 flex flex-col md:flex-row items-center justify-between">
        <p class="text-sm text-gray-500">© 2023 携程旅游景点热点数据分析系统. 保留所有权利.</p>
        <div class="flex gap-4 mt-3 md:mt-0">
          <a class="text-gray-500 hover:text-primary" href="javascript:void(0);">
            <i class="fas fa-question-circle"></i><span class="ml-1 text-sm">帮助中心</span>
          </a>
          <a class="text-gray-500 hover:text-primary" href="javascript:void(0);">
            <i class="fas fa-file-alt"></i><span class="ml-1 text-sm">使用文档</span>
          </a>
          <a class="text-gray-500 hover:text-primary" href="javascript:void(0);">
            <i class="fas fa-envelope"></i><span class="ml-1 text-sm">联系我们</span>
          </a>
        </div>
      </div>
    </footer>
  </div>
</template>

<script setup lang="ts">
/**
 * 说明：
 * - 这个文件把 用例图生成器.html 的结构拆成了“主视图 + 可复用组件”。
 * - 目前为了保证你项目里“一次就能跑起来”，组件写在同一个 SFC 里（局部组件）。
 * - 你后续要真正拆分到目录：
 *   - src/components/common/FilterBar.vue
 *   - src/components/charts/StatsCard.vue
 *   - src/components/common/ChartCard.vue
 *   - src/components/charts/EChart.vue
 *   只需要把下面的 defineComponent 内容搬过去，然后在这里改为 import。
 */

import { computed, defineComponent, h, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import FilterBar from '@/components/common/FilterBar.vue'
import ChartCard from '@/components/common/ChartCard.vue'
import EChart from '@/components/charts/Echart.vue'

// 你项目里如果已经 npm 安装了 echarts：import * as echarts from 'echarts'
// 这里兼容两种：全局 window.echarts 或模块导入
let echartsMod: any = null

type Filters = {
  city: string
  rating: string
  time: string
}

const filters = reactive<Filters>({
  city: 'all',
  rating: 'all',
  time: 'all',
})

const cityOptions = ref<Array<{ label: string; value: string }>>([
  { label: '全部城市', value: 'all' },
  { label: '北京', value: 'beijing' },
  { label: '上海', value: 'shanghai' },
  { label: '广州', value: 'guangzhou' },
  { label: '深圳', value: 'shenzhen' },
  { label: '杭州', value: 'hangzhou' },
])

const overview = reactive({
  cityCount: 32,
  sightCount: '1,256',
  reviewCount: '458,921',
  avgRating: 4.2,
  hotspotCount: 217,
})

const loading = reactive({
  cityAttractions: false,
  cityRadar: false,
  cityHeatmap: false,
  ratingReviewScatter: false,
  topAttractions: false,
  valueForMoney: false,
  wordCloud: false,
  sentimentPie: false,
  sentimentComparison: false,
})

const charts = reactive<Record<string, any>>({
  cityAttractions: null,
  cityRadar: null,
  cityHeatmap: null,
  ratingReviewScatter: null,
  topAttractions: null,
  valueForMoney: null,
  wordCloud: null,
  sentimentPie: null,
  sentimentComparison: null,
})

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

function toast(message: string) {
  // 先不引入 UI 框架，简单 console + alert（你后续可以换成 ElementPlus/Arco 的 Message）
  // eslint-disable-next-line no-console
  console.log('[ScienceAna]', message)
}

async function ensureEcharts() {
  if (echartsMod) return echartsMod
  const w = window as any
  if (w.echarts) {
    echartsMod = w.echarts
    return echartsMod
  }
  try {
    // 动态导入（如果你安装了 echarts）
    echartsMod = await import('echarts')
    return echartsMod
  } catch {
    throw new Error('未找到 echarts：请在项目中安装 echarts 或在 index.html 以 CDN 引入')
  }
}

function onFiltersChange() {
  toast(`已应用筛选：city=${filters.city}, rating=${filters.rating}, time=${filters.time}`)
  // 这里后续改成请求后端接口：按 filters 拉取新数据
  reloadAllCharts()
}

function onExport() {
  toast('导出报告（TODO：对接后端导出接口）')
}

async function loadCityAttractions() {
  loading.cityAttractions = true
  await sleep(200)
  charts.cityAttractions = {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
    xAxis: {
      type: 'category',
      axisTick: { alignWithLabel: true },
      axisLabel: { rotate: 30, interval: 0 },
      data: ['北京', '上海', '广州', '深圳', '杭州', '成都', '西安', '南京', '武汉', '重庆'],
    },
    yAxis: { type: 'value', name: '景点数量' },
    series: [{ name: '景点数量', type: 'bar', barWidth: '60%', data: [128, 156, 95, 87, 112, 103, 98, 82, 76, 90] }],
  }
  loading.cityAttractions = false
}

async function loadCityRadar() {
  loading.cityRadar = true
  await sleep(200)
  const indicator = [
    { name: '风景', max: 5 },
    { name: '服务', max: 5 },
    { name: '设施', max: 5 },
    { name: '交通', max: 5 },
    { name: '性价比', max: 5 },
    { name: '体验', max: 5 },
  ]
  const cities = ['北京', '上海', '杭州', '成都', '西安']
  const data = [
    [4.6, 4.3, 4.5, 4.2, 3.8, 4.4],
    [4.5, 4.4, 4.6, 4.5, 3.7, 4.3],
    [4.8, 4.2, 4.3, 4.0, 4.1, 4.6],
    [4.4, 4.5, 4.2, 3.9, 4.2, 4.5],
    [4.7, 4.1, 4.0, 3.8, 4.0, 4.3],
  ]
  charts.cityRadar = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, data: cities },
    radar: { indicator },
    series: [
      {
        type: 'radar',
        data: cities.map((name, i) => ({ name, value: data[i] })),
      },
    ],
  }
  loading.cityRadar = false
}

async function loadCityHeatmap() {
  loading.cityHeatmap = true
  await sleep(200)
  // 先做一个“散点热度”占位（你要做中国地图 geo，需要额外引入 china 地图 json）
  const cityData = [
    { name: '北京', value: [116.405285, 39.904989, 8200] },
    { name: '上海', value: [121.472644, 31.231706, 9500] },
    { name: '广州', value: [113.280637, 23.125178, 6800] },
    { name: '深圳', value: [114.057865, 22.543096, 5900] },
    { name: '杭州', value: [120.159006, 30.279605, 7200] },
    { name: '成都', value: [104.065735, 30.570206, 6500] },
  ]
  charts.cityHeatmap = {
    tooltip: {
      trigger: 'item',
      formatter: (p: any) => `${p.name}: ${Number(p.value?.[2] ?? 0).toLocaleString()} 条评论`,
    },
    xAxis: { type: 'value', name: '经度' },
    yAxis: { type: 'value', name: '纬度' },
    series: [
      {
        type: 'scatter',
        data: cityData.map((x) => x.value),
        symbolSize: (val: any) => Math.max(8, (val?.[2] ?? 0) / 1000),
      },
    ],
  }
  loading.cityHeatmap = false
}

async function loadRatingReviewScatter() {
  loading.ratingReviewScatter = true
  await sleep(200)
  const scatter = [] as any[]
  for (let i = 0; i < 80; i++) {
    const rating = (3 + Math.random() * 2).toFixed(1)
    const reviews = Math.round(50 + Math.random() * 20000)
    const price = Math.round(0 + Math.random() * 300)
    scatter.push([Number(rating), reviews, price])
  }
  charts.ratingReviewScatter = {
    tooltip: {
      trigger: 'item',
      formatter: (p: any) => `评分: ${p.data[0]}<br/>评论: ${p.data[1]}<br/>价格: ¥${p.data[2]}`,
    },
    xAxis: { type: 'value', name: '评分', min: 0, max: 5 },
    yAxis: { type: 'value', name: '评论量' },
    series: [{ type: 'scatter', data: scatter }],
  }
  loading.ratingReviewScatter = false
}

async function loadTopAttractions() {
  loading.topAttractions = true
  await sleep(200)
  const names = ['故宫博物院', '八达岭长城', '西湖景区', '外滩', '迪士尼', '天安门广场', '兵马俑', '宽窄巷子', '洪崖洞', '鼓浪屿']
  const values = [12500, 11800, 9800, 9600, 9200, 8800, 8300, 7900, 7600, 7200]
  charts.topAttractions = {
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: names, inverse: true },
    series: [{ type: 'bar', data: values }],
  }
  loading.topAttractions = false
}

async function loadValueForMoney() {
  loading.valueForMoney = true
  await sleep(200)
  // 先给一个“综合指数”占位：后端真正算性价比指数（评分、价格、评论量）
  const names = ['景点A', '景点B', '景点C', '景点D', '景点E']
  const score = [4.8, 4.5, 4.2, 4.6, 4.3]
  const index = [92, 88, 76, 85, 80]
  charts.valueForMoney = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['评分', '性价比指数'] },
    xAxis: { type: 'category', data: names },
    yAxis: [{ type: 'value', name: '评分', min: 0, max: 5 }, { type: 'value', name: '指数', min: 0, max: 100 }],
    series: [
      { name: '评分', type: 'line', yAxisIndex: 0, data: score },
      { name: '性价比指数', type: 'bar', yAxisIndex: 1, data: index },
    ],
  }
  loading.valueForMoney = false
}

async function loadWordCloud() {
  loading.wordCloud = true
  await sleep(200)
  // 词云需要 echarts-wordcloud 插件，这里先用柱状图占位
  charts.wordCloud = {
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: ['风景', '人多', '排队', '服务', '值得', '交通', '拍照', '门票'] },
    yAxis: { type: 'value' },
    series: [{ type: 'bar', data: [120, 98, 86, 80, 76, 65, 58, 52] }],
  }
  loading.wordCloud = false
}

async function loadSentimentPie() {
  loading.sentimentPie = true
  await sleep(200)
  charts.sentimentPie = {
    tooltip: { trigger: 'item' },
    series: [
      {
        type: 'pie',
        radius: '65%',
        data: [
          { value: 72, name: '正向' },
          { value: 18, name: '中性' },
          { value: 10, name: '负向' },
        ],
      },
    ],
  }
  loading.sentimentPie = false
}

async function loadSentimentComparison() {
  loading.sentimentComparison = true
  await sleep(200)
  charts.sentimentComparison = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['正向占比', '负向占比'] },
    xAxis: { type: 'category', data: ['4.5+', '4.0-4.4', '3.5-3.9', '3.0-3.4', 'below3'] },
    yAxis: { type: 'value', max: 100 },
    series: [
      { name: '正向占比', type: 'bar', data: [86, 78, 66, 55, 42] },
      { name: '负向占比', type: 'bar', data: [6, 10, 18, 25, 36] },
    ],
  }
  loading.sentimentComparison = false
}

async function reloadAllCharts() {
  await Promise.all([
    loadCityAttractions(),
    loadCityRadar(),
    loadCityHeatmap(),
    loadRatingReviewScatter(),
    loadTopAttractions(),
    loadValueForMoney(),
    loadWordCloud(),
    loadSentimentPie(),
    loadSentimentComparison(),
  ])
}

onMounted(async () => {
  await ensureEcharts()
  await reloadAllCharts()
})

// ----------------------
// Local reusable components
// ----------------------

const StatCard = defineComponent({
  name: 'StatCard',
  props: {
    title: { type: String, required: true },
    value: { type: [String, Number], required: true },
    icon: { type: String, required: true },
    tone: { type: String as any, default: 'primary' },
  },
  setup(props) {
    const toneClass = computed(() => {
      switch (props.tone) {
        case 'secondary':
          return 'bg-secondary-light text-secondary'
        case 'warning':
          return 'bg-warning/10 text-warning'
        case 'success':
          return 'bg-success/10 text-success'
        case 'danger':
          return 'bg-danger/10 text-danger'
        default:
          return 'bg-primary-light text-primary'
      }
    })

    return () =>
      h(
        'div',
        { class: 'bg-white rounded-xl shadow p-5 hover:shadow-md transition-all' },
        [
          h('div', { class: 'flex justify-between items-start' }, [
            h('div', {}, [
              h('p', { class: 'text-info text-sm mb-1' }, props.title),
              h('h3', { class: 'text-2xl font-bold' }, String(props.value)),
            ]),
            h('div', { class: ['w-10 h-10 rounded-full flex items-center justify-center', toneClass.value] }, [
              h('i', { class: ['fas', props.icon] }),
            ]),
          ]),
        ],
      )
  },
})

</script>

<style scoped>
.text-primary {
  color: #165dff;
}
.bg-primary {
  background-color: #165dff;
}
.bg-primary-light {
  background-color: #e8f3ff;
}
.text-secondary {
  color: #36cfc9;
}
.bg-secondary-light {
  background-color: #e6fffa;
}
.text-warning {
  color: #ff7d00;
}
.text-success {
  color: #00b42a;
}
.text-danger {
  color: #f53f3f;
}
.text-info {
  color: #86909c;
}
.bg-light {
  background-color: #f2f3f5;
}
</style>