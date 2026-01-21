<template>
  <!-- 固定高度，避免 ECharts 容器高度为 0 导致空白 -->
  <div ref="el" class="h-[420px] w-full"></div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

/**
 * 城市旅游质量分析（气泡图）
 *
 * 组件只依赖 props.items，不再使用任何 mock。
 * 为避免 view 侧字段命名不一致导致“全是 0 / 暂无数据”，这里做了轻量字段兼容：
 * - 城市名：city_name / cityName / name
 * - 平均热度(X)：heat_avg / heatAvg / heat
 * - 点评量(Y, 千)：comment_k / commentK / comment_sum(原始条数) / commentSum / comments
 * - 景点数(气泡大小)：sight_count / sights / hotSights
 * - 评分均值(tooltip)：score_avg / scoreAvg / score
 */

export type CityQualityItem = {
  // city
  city_name?: string
  cityName?: string
  name?: string

  // x
  heat_avg?: number | string
  heatAvg?: number | string
  heat?: number | string

  // y
  comment_k?: number | string
  commentK?: number | string
  comment_sum?: number | string
  commentSum?: number | string
  comments?: number | string

  // bubble
  sight_count?: number | string
  sights?: number | string
  hotSights?: number | string

  // tooltip
  score_avg?: number | string
  scoreAvg?: number | string
  score?: number | string
}

const props = defineProps<{
  items: CityQualityItem[]
}>()

const el = ref<HTMLDivElement | null>(null)
let chart: echarts.ECharts | null = null
let ro: ResizeObserver | null = null

function toNumber(v: any, fallback = 0) {
  if (v === null || v === undefined || v === '') return fallback
  const n = Number(v)
  return Number.isFinite(n) ? n : fallback
}

function pickCityName(i: CityQualityItem) {
  return ((i.city_name ?? i.cityName ?? i.name) ?? '').toString().trim()
}

function pickHeatAvg(i: CityQualityItem) {
  return toNumber(i.heat_avg ?? i.heatAvg ?? i.heat, 0)
}

function pickCommentsK(i: CityQualityItem) {
  // 优先使用 comment_k(千)
  const directK = toNumber(i.comment_k ?? i.commentK, NaN)
  if (Number.isFinite(directK)) return directK

  // 其次 comment_sum 原始条数 -> /1000
  const raw = toNumber(i.comment_sum ?? i.commentSum ?? i.comments, 0)
  return raw > 0 ? raw / 1000 : 0
}

function pickSights(i: CityQualityItem) {
  return toNumber(i.sight_count ?? i.sights ?? i.hotSights, 0)
}

function pickScoreAvg(i: CityQualityItem) {
  return toNumber(i.score_avg ?? i.scoreAvg ?? i.score, 0)
}

function buildSeriesData() {
  const list = Array.isArray(props.items) ? props.items : []

  // value: [x(heat_avg), y(comment_k 千), sights, score]
  const data = list
    .map(i => {
      const city = pickCityName(i)
      const x = pickHeatAvg(i)
      const y = pickCommentsK(i)
      const sights = pickSights(i)
      const score = pickScoreAvg(i)

      return {
        name: city,
        value: [x, y, sights, score],
        city,
        x,
        commentsK: y,
        sights,
        score,
      }
    })
    // 必须有城市名；且至少有一个维度非 0
    .filter(d => d.city && (d.value[0] > 0 || d.value[1] > 0 || d.value[2] > 0 || d.value[3] > 0))

  return data
}

function computeYMax(seriesData: any[]) {
  if (!seriesData.length) return 10
  const maxV = Math.max(...seriesData.map(d => toNumber(d?.value?.[1], 0)))
  const padded = maxV * 1.12
  return Math.max(10, Math.ceil(padded))
}

function computeXMax(seriesData: any[]) {
  if (!seriesData.length) return 10
  const maxV = Math.max(...seriesData.map(d => toNumber(d?.value?.[0], 0)))
  const padded = maxV * 1.12
  // 保留 1 位小数上限
  return Math.max(5, Math.ceil(padded * 10) / 10)
}

function render() {
  if (!chart) return

  const seriesData = buildSeriesData()
  const yMax = computeYMax(seriesData)
  const xMax = computeXMax(seriesData)

  chart.setOption(
    {
      tooltip: {
        trigger: 'item',
        formatter: (p: any) => {
          const d = p?.data || {}
          const xVal = Number.isFinite(d.x) ? Number(d.x).toFixed(2) : d.x
          const commentsKVal = Number.isFinite(d.commentsK) ? Number(d.commentsK).toFixed(1) : d.commentsK
          const scoreVal = Number.isFinite(d.score) ? Number(d.score).toFixed(2) : d.score
          const sightsVal = Number.isFinite(d.sights) ? d.sights : 0

          return [
            `<b>${d.city ?? ''}</b>`,
            `平均热度：${xVal}`,
            `点评量：${commentsKVal} 千`,
            `景点数：${sightsVal}`,
            `评分均值：${scoreVal}`,
          ].join('<br/>')
        },
      },
      grid: {
        left: 70,
        right: 26,
        top: 22,
        bottom: 60,
        containLabel: true,
      },
      xAxis: {
        name: '平均热度(heat_avg)',
        nameGap: 34,
        nameLocation: 'middle',
        type: 'value',
        min: 0,
        max: xMax,
        scale: true,
        axisLabel: {
          formatter: (v: number) => {
            if (!Number.isFinite(v)) return String(v)
            return v >= 10 ? String(Math.round(v)) : v.toFixed(1)
          },
        },
        splitLine: { show: true },
      },
      yAxis: {
        name: '点评量(千)',
        nameGap: 40,
        nameLocation: 'middle',
        type: 'value',
        scale: true,
        min: 0,
        max: yMax,
        axisLabel: {
          formatter: (v: number) => {
            if (!Number.isFinite(v)) return String(v)
            return `${Math.round(v)}`
          },
        },
        splitLine: { show: true },
      },
      series: [
        {
          type: 'scatter',
          data: seriesData,
          // value: [x(heat_avg), y(comment_k 千), sights, score]
          symbolSize: (val: any) => {
            const sights = toNumber(val?.[2], 0)
            const score = toNumber(val?.[3], 0)

            // 优先用景点数映射气泡大小；没有景点数则用评分兜底
            if (sights > 0) {
              // sights: 0~2000+ 映射到 10~52（使用 sqrt 平滑）
              const s = Math.sqrt(sights)
              const size = 10 + Math.min(42, (s / 50) * 42)
              return size
            }

            // score: 0~5 映射到 10~38
            const clamped = Math.max(0, Math.min(5, score))
            return 10 + (clamped / 5) * 28
          },
          emphasis: {
            focus: 'series',
          },
        },
      ],
    },
    { notMerge: true }
  )

  // 数据为空时给一个友好提示
  if (!seriesData.length) {
    chart.setOption(
      {
        graphic: {
          type: 'text',
          left: 'center',
          top: 'middle',
          style: {
            text: '暂无可用数据',
            fontSize: 14,
            fill: '#999',
          },
        },
      },
      { notMerge: false }
    )
  } else {
    chart.setOption({ graphic: [] as any }, { notMerge: false })
  }
}

async function init() {
  if (!el.value) return

  await nextTick()

  chart = echarts.init(el.value)
  render()

  setTimeout(() => {
    chart?.resize()
  }, 0)

  if ('ResizeObserver' in window) {
    ro = new ResizeObserver(() => {
      chart?.resize()
    })
    ro.observe(el.value)
  }
}

onMounted(() => {
  init()
})

onBeforeUnmount(() => {
  ro?.disconnect()
  ro = null
  chart?.dispose()
  chart = null
})

watch(
  () => props.items,
  () => {
    if (!chart) return
    render()
    nextTick(() => chart?.resize())
  },
  { deep: true }
)
</script>