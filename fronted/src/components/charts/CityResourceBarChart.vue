<template>
  <div ref="el" class="h-[360px] w-full"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

const cities = ['北京', '上海', '广州', '深圳', '杭州', '成都', '重庆', '西安', '武汉', '天津']
const sights = [2100, 1980, 1650, 1580, 1420, 1500, 1380, 1320, 1200, 980]
const comments = [1265, 1182, 962, 905, 812, 790, 731, 682, 601, 420] // 千

function init() {
  if (!el.value) return
  chart = echarts.init(el.value)

  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['景点数', '点评量(千)'] },
    grid: { left: 40, right: 20, top: 40, bottom: 40 },
    xAxis: { type: 'category', data: cities, axisLabel: { rotate: 25 } },
    yAxis: { type: 'value' },
    series: [
      { name: '景点数', type: 'bar', data: sights },
      { name: '点评量(千)', type: 'bar', data: comments },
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