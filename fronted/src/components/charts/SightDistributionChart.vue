<template>
  <div class="relative w-full">
    <!-- 图表容器 -->
    <div ref="chartRef" class="w-full" :style="{ height: height + 'px' }"></div>

    <!-- loading 蒙层 -->
    <div
      v-if="loading"
      class="absolute inset-0 flex items-center justify-center bg-white/70 text-gray-500 text-sm"
    >
      加载中...
    </div>

    <!-- error 提示 -->
    <div
      v-if="!loading && error"
      class="absolute inset-0 flex items-center justify-center text-red-500 text-sm"
    >
      {{ error }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts";

/**
 * ✅ 说明：
 * - 单城市：沿用 buckets（兼容旧逻辑）
 * - 多城市对比：使用 citySeries（每个城市一个 series）
 * - 支持：多系列柱状图 + 多系列散点图
 */

type ChartBucket = {
  bucket_index: number;
  label: string;
  unit?: string;
  count: number;
  comment_sum?: number;
  heat_avg?: number;
  heat_median?: number;
};

type CitySeries = {
  city_id: string;
  city_name: string;
  buckets: ChartBucket[];
};

const props = withDefaults(
  defineProps<{
    chartType: "bar" | "scatter";
    dim: string;

    /** 单城市数据（兼容旧版） */
    buckets?: ChartBucket[];

    /** 多城市对比数据（每个城市一个 series） */
    citySeries?: CitySeries[];

    loading?: boolean;
    error?: string;
    height?: number;
  }>(),
  {
    buckets: () => [],
    citySeries: () => [],
    loading: false,
    error: "",
    height: 520,
  }
);

const chartRef = ref<HTMLDivElement | null>(null);
let chart: echarts.ECharts | null = null;

const isMultiCity = computed(() => (props.citySeries || []).length > 0);

// ✅ 统一的 xLabels：优先取第一个城市的分桶标签；否则取单城市 buckets
const xLabels = computed(() => {
  if (isMultiCity.value) {
    const first = props.citySeries?.[0]?.buckets || [];
    return first.map((b) => b.label ?? "");
  }
  return (props.buckets || []).map((b) => b.label ?? "");
});

// ✅ 计算最大 y（景点数量）
const maxY = computed(() => {
  const all: number[] = [];

  if (isMultiCity.value) {
    for (const s of props.citySeries || []) {
      for (const b of s.buckets || []) {
        all.push(Number(b.count ?? 0));
      }
    }
  } else {
    for (const b of props.buckets || []) {
      all.push(Number(b.count ?? 0));
    }
  }

  const m = all.length ? Math.max(...all) : 0;
  // ✅ 空数据也要显示坐标轴，因此至少给 1
  return m > 0 ? Math.ceil(m * 1.15) : 1;
});

// dim 文案
const dimLabel = computed(() => {
  const map: Record<string, string> = {
    comment_count: "评论总量区间",
    score: "评分区间",
    good_rate: "好评率区间",
    bad_rate: "差评区间",
    distance_km: "距离区间",
    price: "价格区间",
  };
  return map[props.dim] ?? "区间";
});

function safeGetBucketByLabel(buckets: ChartBucket[], label: string): ChartBucket | undefined {
  return (buckets || []).find((b) => (b.label ?? "") === label);
}

function buildOption(): echarts.EChartsOption {
  const useBar = props.chartType === "bar";

  // ✅ 多城市：固定配色（蓝/绿/黄...），避免多系列被渲染成同色
  const cityColorPalette = [
    "#1d4ed8", // 蓝
    "#22c55e", // 绿
    "#f59e0b", // 黄
    "#a855f7", // 紫
    "#06b6d4", // 青
    "#ef4444", // 红
  ];

  const getCitySeriesName = (s: CitySeries, idx: number) => {
    const name = (s?.city_name || s?.city_id || "").trim();
    return name.length ? name : `城市${idx + 1}`;
  };

  // ✅ 单城市 yValues（景点数量）
  const singleY = (props.buckets || []).map((b) => Number(b.count ?? 0));

  // ✅ 多城市：每个城市一个 series（柱状图）
  const multiSeriesBar = (props.citySeries || []).map((s, idx) => {
    const seriesName = getCitySeriesName(s, idx);
    const seriesColor = cityColorPalette[idx % cityColorPalette.length];

    const alignedData = xLabels.value.map((lbl) => {
      const b = safeGetBucketByLabel(s.buckets || [], lbl);
      return {
        value: Number(b?.count ?? 0),
        bucket: {
          bucket_index: Number(b?.bucket_index ?? 0),
          label: String(b?.label ?? lbl),
          unit: b?.unit,
          count: Number(b?.count ?? 0),
          comment_sum: Number(b?.comment_sum ?? 0),
          heat_avg: Number(b?.heat_avg ?? 0),
          heat_median: Number(b?.heat_median ?? 0),
        },
      };
    });

    return {
      name: seriesName,
      type: "bar",
      data: alignedData,
      barMaxWidth: 26,
      itemStyle: {
        borderRadius: [6, 6, 0, 0],
        // ✅ 每个城市固定不同颜色
        color: seriesColor,
      },
      emphasis: {
        focus: "series",
      },
    } as any;
  });

  // ✅ 多城市：每个城市一个 series（散点图）
  const multiSeriesScatter = (props.citySeries || []).map((s, idx) => {
    const seriesName = getCitySeriesName(s, idx);
    const seriesColor = cityColorPalette[idx % cityColorPalette.length];

    const points = xLabels.value.map((lbl, xIdx) => {
      const b = safeGetBucketByLabel(s.buckets || [], lbl);
      return {
        value: [xIdx, Number(b?.count ?? 0)],
        bucket: {
          bucket_index: Number(b?.bucket_index ?? xIdx),
          label: String(b?.label ?? lbl),
          unit: b?.unit,
          count: Number(b?.count ?? 0),
          comment_sum: Number(b?.comment_sum ?? 0),
          heat_avg: Number(b?.heat_avg ?? 0),
          heat_median: Number(b?.heat_median ?? 0),
        },
      };
    });

    return {
      name: seriesName,
      type: "scatter",
      symbolSize: 12,
      data: points,
      itemStyle: {
        color: seriesColor,
      },
      emphasis: {
        focus: "series",
      },
    } as any;
  });

  // ✅ 单城市柱状图 series
  const seriesBarSingle = {
    name: "景点数量",
    type: "bar",
    data: singleY,
    barMaxWidth: 48,
    itemStyle: {
      borderRadius: [8, 8, 0, 0],
      // ✅ 蓝->青 渐变（单城市展示更高级）
      color: new (echarts as any).graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: "#1d4ed8" },
        { offset: 1, color: "#22c55e" },
      ]),
    },
  };

  // ✅ 单城市散点图：x=桶序号(0~n)，y=景点数量
  const seriesScatterSingle = {
    name: "景点数量",
    type: "scatter",
    symbolSize: 14,
    data: (props.buckets || []).map((b, idx) => [idx, Number(b.count ?? 0)]),
    itemStyle: {
      color: "#2563eb",
    },
  };

  const option: echarts.EChartsOption = {
    grid: {
      left: 64,
      right: 30,
      top: isMultiCity.value ? 40 : 40,
      bottom: isMultiCity.value ? 110 : 80,
      containLabel: true,
    },

    legend: isMultiCity.value
      ? {
          show: true,
          bottom: 12,
          left: "center",
          type: "scroll",
          itemWidth: 22,
          itemHeight: 8,
          icon: "roundRect",
          // ✅ 明确 legend 显示哪些城市（颜色杠 + 城市名）
          data: (props.citySeries || []).map((s, idx) => getCitySeriesName(s, idx)),
          textStyle: { color: "#374151", fontSize: 12 },
        }
      : undefined,

    xAxis: {
      type: "category",
      data: xLabels.value,
      name: dimLabel.value,
      nameLocation: "middle",
      nameGap: 50,
      axisLabel: {
        rotate: 28,
        color: "#6b7280",
        fontSize: 12,
      },
      axisLine: { lineStyle: { color: "#9ca3af" } },
      axisTick: { alignWithLabel: true },
    },

    yAxis: {
      type: "value",
      name: "景点数量",
      min: 0,
      max: maxY.value,
      axisLabel: {
        color: "#6b7280",
      },
      splitLine: {
        lineStyle: { color: "#e5e7eb" },
      },
    },

    tooltip: {
      trigger: isMultiCity.value && useBar ? "item" : useBar ? "axis" : "item",
      axisPointer: { type: useBar ? "shadow" : "line" },
      backgroundColor: "rgba(255,255,255,0.98)",
      borderColor: "#d1d5db",
      borderWidth: 1,
      textStyle: { color: "#111827" },
      extraCssText: "box-shadow: 0 10px 30px rgba(0,0,0,0.12); border-radius: 10px;",
      formatter: (params: any) => {
        // ✅ 多城市 + 柱状图：hover 到哪根柱子，就只显示该柱子
        if (isMultiCity.value && useBar && params && !Array.isArray(params)) {
          const idx = params?.dataIndex ?? 0;
          const label = xLabels.value[idx] ?? "";
          // ✅ 这里必须是城市名（避免出现 series0/series1）
          const cityName = String(params?.seriesName ?? "").trim();
          const bucket = params?.data?.bucket;

          const count = Number(bucket?.count ?? params?.data?.value ?? params?.value ?? 0);
          const commentSum = Number(bucket?.comment_sum ?? 0);
          const heatAvg = Number(bucket?.heat_avg ?? 0);
          const heatMedian = Number(bucket?.heat_median ?? 0);

          return `
            <div style="min-width: 200px; padding: 4px 2px;">
              <div style="font-weight: 700; font-size: 14px; margin-bottom: 6px;">${label}</div>
              <div style="color:#6b7280; font-size: 12px; margin-bottom: 6px;">${cityName}</div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">景点数量</span>
                <span style="font-weight:600;">${count}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">评论总量</span>
                <span style="font-weight:600;">${commentSum}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">平均热度</span>
                <span style="font-weight:600;">${heatAvg ? heatAvg.toFixed(2) : "0.00"}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">热度中位数</span>
                <span style="font-weight:600;">${heatMedian ? heatMedian.toFixed(2) : "0.00"}</span>
              </div>
            </div>
          `;
        }

        // ✅ 多城市 + 散点图：hover 到该点，仅显示该城市该桶信息
        if (isMultiCity.value && !useBar && params && !Array.isArray(params)) {
          const idx = params?.data?.value?.[0] ?? params?.data?.[0] ?? params?.dataIndex ?? 0;
          const label = xLabels.value[idx] ?? "";
          // ✅ 这里必须是城市名（避免出现 series0/series1）
          const cityName = String(params?.seriesName ?? "").trim();
          const bucket = params?.data?.bucket;

          const count = Number(bucket?.count ?? params?.data?.value?.[1] ?? params?.value?.[1] ?? 0);
          const commentSum = Number(bucket?.comment_sum ?? 0);
          const heatAvg = Number(bucket?.heat_avg ?? 0);
          const heatMedian = Number(bucket?.heat_median ?? 0);

          return `
            <div style="min-width: 200px; padding: 4px 2px;">
              <div style="font-weight: 700; font-size: 14px; margin-bottom: 6px;">${label}</div>
              <div style="color:#6b7280; font-size: 12px; margin-bottom: 6px;">${cityName}</div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">景点数量</span>
                <span style="font-weight:600;">${count}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">评论总量</span>
                <span style="font-weight:600;">${commentSum}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">平均热度</span>
                <span style="font-weight:600;">${heatAvg ? heatAvg.toFixed(2) : "0.00"}</span>
              </div>
              <div style="display:flex; justify-content:space-between; margin: 2px 0;">
                <span style="color:#6b7280;">热度中位数</span>
                <span style="font-weight:600;">${heatMedian ? heatMedian.toFixed(2) : "0.00"}</span>
              </div>
            </div>
          `;
        }

        // ✅ 单城市：沿用原 tooltip 结构
        const i =
          Array.isArray(params) && params.length
            ? params[0]?.dataIndex
            : params?.dataIndex ?? 0;
        const b = (props.buckets || [])?.[i];
        if (!b) return "";

        const commentSum = Number(b.comment_sum ?? 0);
        const heatAvg = Number(b.heat_avg ?? 0);
        const heatMedian = Number(b.heat_median ?? 0);

        return `
          <div style="min-width: 180px; padding: 4px 2px;">
            <div style="font-weight: 700; font-size: 14px; margin-bottom: 6px;">
              ${b.label}
            </div>
            <div style="display:flex; justify-content:space-between; margin: 2px 0;">
              <span style="color:#6b7280;">景点数量</span>
              <span style="font-weight:600;">${Number(b.count ?? 0)}</span>
            </div>
            <div style="display:flex; justify-content:space-between; margin: 2px 0;">
              <span style="color:#6b7280;">评论总量</span>
              <span style="font-weight:600;">${commentSum}</span>
            </div>
            <div style="display:flex; justify-content:space-between; margin: 2px 0;">
              <span style="color:#6b7280;">平均热度</span>
              <span style="font-weight:600;">${heatAvg ? heatAvg.toFixed(2) : "0.00"}</span>
            </div>
            <div style="display:flex; justify-content:space-between; margin: 2px 0;">
              <span style="color:#6b7280;">热度中位数</span>
              <span style="font-weight:600;">${heatMedian ? heatMedian.toFixed(2) : "0.00"}</span>
            </div>
          </div>
        `;
      },
    },

    series: useBar
      ? (isMultiCity.value ? multiSeriesBar : [seriesBarSingle as any])
      : (isMultiCity.value ? multiSeriesScatter : [seriesScatterSingle as any]),
  };

  return option;
}

async function render() {
  if (!chartRef.value) return;

  await nextTick();

  if (!chart) {
    chart = echarts.init(chartRef.value);
  }

  const option = buildOption();
  chart.setOption(option, true);
}

function resize() {
  chart?.resize();
}

watch(
  () => [props.chartType, props.dim, props.buckets, props.citySeries],
  async () => {
    await render();
  },
  { deep: true }
);

onMounted(async () => {
  await render();
  window.addEventListener("resize", resize);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", resize);
  chart?.dispose();
  chart = null;
});
</script>