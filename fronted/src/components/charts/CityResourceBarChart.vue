<template>
  <div ref="el" class="h-[360px] w-full"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

// ✅ 强制只用 props.items（不再存在任何 mock 数据）
// 字段映射：name / hotSights / comments
// comments 是“原始条数”，图表展示为“千”，tooltip 同时展示“千 + 原始条数”
const props = defineProps<{
  items: Array<{
    name: string
    hotSights: number
    comments: number
  }>
}>()

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null

function buildOption() {
  const cities = (props.items || []).map((i) => i.name)
  const sights = (props.items || []).map((i) => Number(i.hotSights ?? 0))

  // 图表展示统一为“千”（数值更稳定）
  const commentsK = (props.items || []).map((i) => {
    const raw = Number(i.comments ?? 0)
    // 千为单位：保留 1 位小数，便于对比
    return Number((raw / 1000).toFixed(1))
  })

  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params: any) => {
        if (!params || !params.length) return ''

        const idx = params[0].dataIndex
        const city = cities[idx] ?? ''
        const sightVal = sights[idx] ?? 0
        const cmtKVal = commentsK[idx] ?? 0
        const cmtRaw = Number(props.items?.[idx]?.comments ?? 0)

        // 统一展示：点评量(千) + 原始条数
        return [
          `${city}`,
          `景点数：${sightVal}`,
          `点评量：${cmtKVal} k（${cmtRaw.toLocaleString()} 条）`,
        ].join('<br/>')
      },
    },
    legend: { data: ['景点数', '点评量(k)'] },
    grid: { left: 40, right: 20, top: 40, bottom: 40 },
    xAxis: {
      type: 'category',
      data: cities,
      axisLabel: { rotate: 25 },
    },
    yAxis: { type: 'value' },
    series: [
      { name: '景点数', type: 'bar', data: sights },
      { name: '点评量(k)', type: 'bar', data: commentsK },
    ],
  }
}

function render() {
  if (!chart) return
  chart.setOption(buildOption(), true)
}

function init() {
  if (!el.value) return
  chart = echarts.init(el.value)
  render()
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

// ✅ props.items 一变化就刷新图表（保证真实 API 数据到达后生效）
watch(
  () => props.items,
  () => {
    if (!chart) return
    render()
  },
  { deep: true }
)
</script>