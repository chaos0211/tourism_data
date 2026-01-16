<template>
  <div ref="el" class="h-[360px] w-full"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const data = [
  { city: '北京', heat: 92.3, commentsK: 1265, score: 4.8 },
  { city: '上海', heat: 90.1, commentsK: 1182, score: 4.7 },
  { city: '广州', heat: 86.7, commentsK: 962, score: 4.6 },
  { city: '深圳', heat: 85.4, commentsK: 905, score: 4.5 },
  { city: '杭州', heat: 84.9, commentsK: 812, score: 4.7 },
  { city: '成都', heat: 83.8, commentsK: 790, score: 4.8 },
  { city: '重庆', heat: 82.1, commentsK: 731, score: 4.6 },
  { city: '西安', heat: 80.6, commentsK: 682, score: 4.7 },
  { city: '武汉', heat: 79.4, commentsK: 601, score: 4.5 },
  { city: '天津', heat: 77.2, commentsK: 420, score: 4.4 },
]

function init() {
  if (!el.value) return
  chart = echarts.init(el.value)

  chart.setOption({
    tooltip: {
      formatter: (p: any) => {
        const d = p.data
        return `${d.city}<br/>热度：${d.heat}<br/>点评量：${d.commentsK}k<br/>均分：${d.score}`
      },
    },
    grid: { left: 50, right: 20, top: 20, bottom: 40 },
    xAxis: { name: 'heat_score', type: 'value' },
    yAxis: { name: 'comment_count_all(k)', type: 'value' },
    series: [
      {
        type: 'scatter',
        symbolSize: (val: any) => {
          const score = val[2]
          return 10 + (score - 4.2) * 25
        },
        data: data.map(d => ({
          value: [d.heat, d.commentsK, d.score],
          city: d.city,
          heat: d.heat,
          commentsK: d.commentsK,
          score: d.score,
        })),
      },
    ],
  })
}

function onResize() {
  chart?.resize()
}

onMounted(() => {
  init()
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  chart?.dispose()
  chart = null
})
</script>