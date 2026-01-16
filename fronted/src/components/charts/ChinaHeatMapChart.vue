<template>
  <div ref="el" class="w-full h-[420px]"></div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts";
import chinaGeoJson from "@/assets/maps/china.json";

type HeatMapItem = { name: string; value: number };

const props = defineProps<{ data: HeatMapItem[] }>();
const emit = defineEmits<{ (e: "select", cityName: string): void }>();

const el = ref<HTMLDivElement | null>(null);
let chart: echarts.ECharts | null = null;

function render() {
  if (!chart) return;

  chart.setOption({
    tooltip: {
      trigger: "item",
      formatter: (p: any) => `${p.name}: ${p.value ?? "-"}`,
    },
    visualMap: {
      min: 0,
      max: 100,
      left: 10,
      bottom: 10,
      text: ["高", "低"],
      calculable: true,
    },
    series: [
      {
        name: "热度",
        type: "map",
        map: "china",
        roam: true,
        emphasis: { label: { show: true } },
        data: props.data,
      },
    ],
  });
}

onMounted(() => {
  if (!el.value) return;

  // 注册地图（这是关键）
  echarts.registerMap("china", chinaGeoJson as any);

  chart = echarts.init(el.value);
  chart.on("click", (params: any) => {
    if (params?.name) emit("select", params.name);
  });

  render();

  const onResize = () => chart?.resize();
  window.addEventListener("resize", onResize);

  onBeforeUnmount(() => {
    window.removeEventListener("resize", onResize);
  });
});

watch(
  () => props.data,
  () => render(),
  { deep: true }
);

onBeforeUnmount(() => {
  chart?.dispose();
  chart = null;
});
</script>