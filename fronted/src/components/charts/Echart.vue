

<template>
  <div class="w-full">
    <div
      ref="elRef"
      class="w-full rounded-lg"
      :style="{ width, height }"
    />

    <div v-if="!option" class="text-xs text-info mt-2">暂无数据</div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

type Renderer = 'canvas' | 'svg'

type EChartsOption = Record<string, any>

const props = withDefaults(
  defineProps<{
    option?: EChartsOption | null
    height?: string
    width?: string
    autoresize?: boolean
    theme?: string | Record<string, any> | null
    renderer?: Renderer
  }>(),
  {
    option: null,
    height: '350px',
    width: '100%',
    autoresize: true,
    theme: null,
    renderer: 'canvas',
  },
)

const elRef = ref<HTMLDivElement | null>(null)
let instance: any = null
let ro: ResizeObserver | null = null

async function resolveEcharts() {
  // Prefer npm import if available; fallback to window.echarts
  try {
    const mod: any = await import('echarts')
    return mod?.default ?? mod
  } catch {
    const w = window as any
    if (w?.echarts) return w.echarts
    throw new Error('ECharts 未找到：请安装 echarts 或在 index.html 以 CDN 引入 window.echarts')
  }
}

async function init() {
  if (!elRef.value) return
  const echarts: any = await resolveEcharts()

  if (instance) {
    instance.dispose?.()
    instance = null
  }

  instance = echarts.init(elRef.value, props.theme ?? undefined, { renderer: props.renderer })

  if (props.option) {
    instance.setOption(props.option, true)
  }
}

function resize() {
  instance?.resize?.()
}

function dispose() {
  if (ro) {
    ro.disconnect()
    ro = null
  }
  instance?.dispose?.()
  instance = null
}

watch(
  () => props.option,
  (opt) => {
    if (!instance) return
    if (!opt) {
      instance.clear?.()
      return
    }
    instance.setOption(opt, true)
  },
  { deep: true },
)

watch(
  () => [props.theme, props.renderer],
  async () => {
    // theme/renderer 改变需要重建实例
    await init()
  },
)

onMounted(async () => {
  await init()

  if (props.autoresize) {
    window.addEventListener('resize', resize)

    // Use ResizeObserver if supported for more accurate container resize
    if ('ResizeObserver' in window && elRef.value) {
      ro = new ResizeObserver(() => resize())
      ro.observe(elRef.value)
    }
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  dispose()
})

function getInstance() {
  return instance
}

defineExpose({ getInstance, resize })
</script>

<style scoped>
.text-info {
  color: #86909c;
}
</style>