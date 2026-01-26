<template>
  <div class="min-h-screen bg-gray-50">
    <!-- 页面标题 -->
    <div class="mx-6 pt-8">
      <div class="text-4xl font-extrabold text-gray-900 tracking-tight">城市景点数据分析</div>
      <div class="mt-2 text-sm text-gray-500">全国景点数据统计与分析平台</div>
    </div>

    <!-- 筛选栏（完全复刻 tt.html 样式） -->
    <div class="mx-6 mt-6">
      <SightDistributionFilterBar
        v-model:chartType="chartType"
        v-model:dim="dim"
        v-model:cityIds="cityIds"
        :city-options="cityOptions"
        @reset="onReset"
        @cityKeywordChange="onCityKeywordChange"
      />

      <!-- ✅ 是否过滤“评论=0”的景点（用户可控） -->
      <div class="mt-4 flex items-center gap-3">
        <button
          type="button"
          class="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
          :class="ignoreZeroComments ? 'bg-blue-600' : 'bg-gray-300'"
          @click="ignoreZeroComments = !ignoreZeroComments"
          aria-label="toggle-ignore-zero-comments"
        >
          <span
            class="inline-block h-5 w-5 transform rounded-full bg-white transition-transform"
            :class="ignoreZeroComments ? 'translate-x-5' : 'translate-x-1'"
          />
        </button>
        <div class="text-sm text-gray-700">
          过滤评论为 0 的景点
          <span class="text-gray-400">（关闭后会包含无评论/无评分样本）</span>
        </div>
      </div>
    </div>

    <!-- 主图表区域 -->
    <div class="mx-6 mt-6 bg-white border border-gray-200 rounded-xl shadow-sm">
      <div class="relative p-6">
        <!-- 图表标题 -->
        <div class="text-center text-sm font-semibold text-gray-700 mb-4">
          {{ chartTitle }}
        </div>

        <!-- 右上角热度滑条卡片（复刻 tt.html） -->
        <HeatRangeCard v-model:min="heatMin" v-model:max="heatMax" />

        <!-- 图表 -->
        <div class="mt-4">
          <SightDistributionChart
            :chart-type="chartType"
            :dim="dim"
            :buckets="chartBuckets"
            :series="chartSeries"
            :city-series="chartSeries"
            :citySeries="chartSeries"
            :loading="loading"
            :error="errorMsg"
          />
        </div>
      </div>
    </div>

    <div class="h-10"></div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import SightDistributionFilterBar from "@/components/common/SightDistributionFilterBar.vue";
import HeatRangeCard from "@/components/common/HeatRangeCard.vue";
import SightDistributionChart from "@/components/charts/SightDistributionChart.vue";

// ✅ API 统一在 fronted/src/api/analytics.ts 封装
import { fetchCitySearchOptions, fetchSightHeatDistribution } from "@/api/analytics";

type CityItem = { city_id: string; city_name: string; province?: string | null };

type HeatBucket = {
  // 多城市维度（可选）
  city_id?: string;
  city_name?: string;

  bucket_index: number;
  label: string;
  unit?: string;

  // 后端返回的统计字段
  sight_count: number;
  comment_sum?: number;
  heat_avg?: number;
  heat_median?: number;
};

type HeatDistSeries = {
  city_id: string | null;
  city_name: string;
  buckets: HeatBucket[];
};

type HeatDistResp = {
  // 新版返回结构：后端返回 meta + series
  meta?: Record<string, any>;
  series?: HeatDistSeries[];

  // 兼容旧字段（如果后端仍返回 buckets/items）
  items?: HeatBucket[];
  buckets?: HeatBucket[];
};

// ✅ 给图表组件的“稳定输入结构”，避免后端字段改动导致图表空白
export type ChartBucket = {
  bucket_index: number;
  label: string;
  unit: string;
  count: number; // sight_count 的别名
  comment_sum: number;
  heat_avg: number;
  heat_median: number;
};

// ✅ 多系列结构（每个城市一组柱子 / 点）
export type ChartSeries = {
  // ✅ 兼容图表组件的多种字段命名
  key: string; // city_id 或 nationwide
  city_id: string | null; // 兼容：图表组件可能使用 city_id
  name: string; // 城市名
  city_name: string; // 兼容：图表组件可能使用 city_name
  buckets: ChartBucket[];
};

/** -----------------------------
 * 复刻 tt.html 的状态变量
 * ------------------------------*/

// 视图类型（只保留柱状图 / 散点图）
const chartType = ref<"bar" | "scatter">("bar");

// 数据分析类型（对应后端分桶维度 x）
const dim = ref<string>("comment_count");

// 城市（多选，最多 3 个，由 FilterBar 内部约束）
const cityIds = ref<string[]>([]);

// 城市搜索输入关键字（由 FilterBar 的 emit 驱动）
const cityKeyword = ref<string>("");

// 城市候选（搜索 API 返回）
const cityOptions = ref<CityItem[]>([]);

// ✅ 记录“城市 id -> 城市名”，用于 series.name 展示
const cityNameMap = ref<Record<string, string>>({});

// 热度滑条：0-10（双端范围）
const heatMin = ref<number>(0);
const heatMax = ref<number>(10);

// 单系列 buckets（兼容旧图表输入；也作为默认 series 的第一组展示）
const buckets = ref<HeatBucket[]>([]);

// 多城市 buckets：key=city_id
const bucketsByCity = ref<Record<string, HeatBucket[]>>({});

const loading = ref(false);
const errorMsg = ref("");

// ✅ 用户可控：是否过滤评论为 0 的景点
const ignoreZeroComments = ref<boolean>(true);

/** -----------------------------
 * 统一映射函数：后端 buckets -> ChartBucket[]
 * ------------------------------*/
function mapToChartBuckets(input: HeatBucket[]): ChartBucket[] {
  return (input || []).map((b) => {
    return {
      bucket_index: Number((b as any).bucket_index ?? 0),
      label: String((b as any).label ?? ""),
      unit: String((b as any).unit ?? ""),
      count: Number((b as any).sight_count ?? 0),
      comment_sum: Number((b as any).comment_sum ?? 0),
      heat_avg: Number((b as any).heat_avg ?? 0),
      heat_median: Number((b as any).heat_median ?? 0),
    };
  });
}

// ✅ 单系列：给老图表兼容输入
const chartBuckets = computed<ChartBucket[]>(() => {
  return mapToChartBuckets(buckets.value || []);
});

// ✅ 多系列：给“多城市对比”图表输入
const chartSeries = computed<ChartSeries[]>(() => {
  // 1) 如果有选城市：按 cityIds 顺序输出 series
  if (cityIds.value.length) {
    return cityIds.value.map((cid) => {
      const name = cityNameMap.value[cid] || cid;
      const bs = bucketsByCity.value[cid] || [];
      return {
        key: cid,
        city_id: cid,
        name,
        city_name: name,
        buckets: mapToChartBuckets(bs),
      };
    });
  }

  // 2) 全国默认：单 series
  return [
    {
      key: "nationwide",
      city_id: null,
      name: "全国",
      city_name: "全国",
      buckets: mapToChartBuckets(buckets.value || []),
    },
  ];
});

// 图表标题（复刻样式）
const chartTitle = computed(() => {
  const map: Record<string, string> = {
    comment_count: "景点评价总量分布",
    score: "景点评分分布",
    good_rate: "景点好评率分布",
    bad_rate: "景点差评率分布",
    distance_km: "距市中心距离分布",
    price: "门票价格分布",
  };
  return map[dim.value] ?? "景点数据分布";
});

/** -----------------------------
 * 数据加载（全国默认 / 多城市对比）
 * ------------------------------*/
async function loadDistribution() {
  loading.value = true;
  errorMsg.value = "";

  try {
    // ✅ 统一一次请求：cityIds 有几个就传几个
    // 注意：axios 数组序列化由 api/analytics.ts 负责（这里直接传数组）
    const params: Record<string, any> = {
      dim: dim.value,
      heat_min: heatMin.value,
      heat_max: heatMax.value,
      ignore_zero_comments: ignoreZeroComments.value,
      min_comments: ignoreZeroComments.value ? 1 : 0,
    };

    if (cityIds.value.length) {
      params.city_ids = cityIds.value;
    }

    const resp = (await fetchSightHeatDistribution(params)) as HeatDistResp;

    // ✅ 新版：后端返回 meta + series
    if (Array.isArray(resp?.series) && resp.series.length > 0) {
      // 多城市：后端直接返回 series[]（每个城市一套 buckets）
      if (cityIds.value.length) {
        const grouped: Record<string, HeatBucket[]> = {};

        // 初始化，保证图表顺序稳定
        for (const cid of cityIds.value) grouped[cid] = [];

        for (const s of resp.series) {
          const cid = s.city_id ?? null;
          const name = s.city_name;

          // 只接受当前选中的城市（或 nationwide=null）
          if (cid && !grouped[cid]) grouped[cid] = [];

          if (cid) {
            grouped[cid] = Array.isArray(s.buckets) ? s.buckets : [];
            if (name) {
              cityNameMap.value = { ...cityNameMap.value, [cid]: name };
            }
          }
        }

        bucketsByCity.value = grouped;

        // 兼容旧输入：buckets 用第一座城市
        const first = cityIds.value[0];
        buckets.value = grouped[first] || [];
        return;
      }

      // 全国默认：取第一条（通常是 city_name=全国）
      const firstSeries = resp.series[0];
      buckets.value = Array.isArray(firstSeries?.buckets) ? firstSeries.buckets : [];
      bucketsByCity.value = {};
      return;
    }

    // ✅ 旧版兼容：items / buckets
    const rawItems: HeatBucket[] = (resp?.items || resp?.buckets || []) as HeatBucket[];

    // 多城市：旧版没拆分时，兜底把全部数据塞给第一个城市
    if (cityIds.value.length) {
      const grouped: Record<string, HeatBucket[]> = {};
      for (const cid of cityIds.value) grouped[cid] = [];

      const first = cityIds.value[0];
      grouped[first] = rawItems;
      bucketsByCity.value = grouped;
      buckets.value = grouped[first] || [];
      return;
    }

    // 全国默认
    buckets.value = rawItems;
    bucketsByCity.value = {};
  } catch (e: any) {
    buckets.value = [];
    bucketsByCity.value = {};
    errorMsg.value = e?.response?.data?.detail || e?.message || "";
  } finally {
    loading.value = false;
  }
}

/** -----------------------------
 * 重置筛选条件（FilterBar 已实现重置，这里兜底保证状态一致）
 * ------------------------------*/
function onReset() {
  chartType.value = "bar";
  dim.value = "comment_count";
  heatMin.value = 0;
  heatMax.value = 10;
  cityIds.value = [];
  cityKeyword.value = "";
  cityOptions.value = [];
  bucketsByCity.value = {};
}

/** -----------------------------
 * 处理 FilterBar 传来的城市关键字变更事件
 * ------------------------------*/
function onCityKeywordChange(keyword: string) {
  cityKeyword.value = keyword ?? "";
}

/** -----------------------------
 * 城市搜索（debounced）
 * ------------------------------*/
let citySearchTimer: any = null;

async function runCitySearch(q: string) {
  const keyword = (q || "").trim();
  if (!keyword) {
    cityOptions.value = [];
    return;
  }
  try {
    const items = await fetchCitySearchOptions({ q: keyword });
    cityOptions.value = Array.isArray(items) ? items : [];

    // ✅ 维护 id->name 映射（用于 series.name）
    const merged: Record<string, string> = { ...cityNameMap.value };
    for (const c of cityOptions.value) {
      merged[c.city_id] = c.city_name;
    }
    cityNameMap.value = merged;
  } catch {
    cityOptions.value = [];
  }
}

/** -----------------------------
 * Watch：任何条件变化都自动刷新
 * ------------------------------*/
watch([chartType, dim], async () => {
  await loadDistribution();
});

watch([heatMin, heatMax], async () => {
  await loadDistribution();
});

watch([ignoreZeroComments], async () => {
  await loadDistribution();
});

watch(
  cityIds,
  async () => {
    await loadDistribution();
  },
  { deep: true }
);

watch(cityKeyword, (q) => {
  if (citySearchTimer) clearTimeout(citySearchTimer);
  citySearchTimer = setTimeout(() => {
    runCitySearch(q);
  }, 300);
});

/** -----------------------------
 * Mount：初始化候选项 + 拉一次全国数据
 * ------------------------------*/
onMounted(async () => {
  cityOptions.value = [];
  await loadDistribution();
});
</script>