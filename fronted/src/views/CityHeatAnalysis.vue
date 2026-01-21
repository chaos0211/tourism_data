<template>
  <div class="p-6 space-y-6">
    <!-- 页面标题区 -->
    <div class="flex flex-col gap-2">
      <h1 class="text-2xl font-bold">城市热度分析</h1>
      <p class="text-sm text-slate-500">
        基于 heat_score、comment_count_all 等指标，对城市旅游热度进行空间分布与结构对比分析
      </p>
    </div>

    <!-- 顶部指标卡 -->
    <div class="grid grid-cols-1 md:grid-cols-4 gap-4">
      <MetricCard title="覆盖城市数" :value="summary.cityCount" suffix="个" icon="fas fa-city" />
      <MetricCard title="高热度景点总数" :value="summary.hotSightCount" suffix="个" icon="fas fa-fire-alt" />
      <MetricCard title="评论总量" :value="summary.totalComments" suffix="条" icon="fas fa-comment-alt" />
      <MetricCard title="平均热度" :value="summary.avgHeat" suffix="" icon="fas fa-chart-line" />
    </div>

    <!-- 空间分布：地图 + 排行榜 -->
    <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div class="lg:col-span-2 bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="中国城市旅游热度分布"
          desc="热度值越高颜色越深（省份点击仅用于查看，不联动右侧榜单）"
        />
        <ChinaHeatMapChart class="mt-4" :data="heatMapData" />

        <div class="mt-3 text-xs text-slate-500 flex items-center gap-2">
          <span>当前范围：全国</span>
        </div>
      </div>

      <div class="bg-white rounded-xl shadow p-5 flex flex-col h-[520px]">
        <SectionHeader
          title="城市热度排行榜（全国Top10）"
          desc="按综合热度指数排序（全国Top城市），点击城市查看城市详情"
        />

        <!-- 只让榜单区域滚动，标题固定 -->
        <div class="mt-4 flex-1 overflow-y-auto pr-2">
          <CityRankList :items="rankList" @select="handleCitySelect" />
        </div>
      </div>
    </div>

    <!-- 结构分析：柱状 + 气泡 -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="城市旅游资源对比"
        />
        <CityResourceBarChart class="mt-4" :items="resourceTop10" />
      </div>

      <div class="bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="城市旅游质量分析"
        />
        <CityQualityBubbleChart class="mt-4" :items="qualityItems" />
      </div>
    </div>

    <!-- 城市深度剖析 -->
    <div class="bg-white rounded-xl shadow p-5">
      <SelectedCityHeader :city="selectedCity" @view-trend="onViewTrend" />

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-8 mt-6">
        <div class="lg:col-span-4">
          <h3 class="text-lg font-bold mb-4">高热度景点 Top10</h3>
          <AttractionTopList :items="selectedCity.topSights" />
        </div>

        <div class="lg:col-span-8">
          <div class="flex items-center justify-between mb-3">
            <h3 class="text-lg font-bold">热度趋势（示例占位）</h3>
            <span class="text-xs text-slate-500">后续可接入按月 comment_date 统计</span>
          </div>
          <div class="border border-slate-200 rounded-lg p-3">
            <TrendLineChart :items="selectedCity.trend" />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted } from "vue";

import MetricCard from "@/components/common/MetricCard.vue";
import SectionHeader from "@/components/common/SectionHeader.vue";
import CityRankList from "@/components/common/CityRankList.vue";
import SelectedCityHeader from "@/components/common/SelectedCityHeader.vue";
import AttractionTopList from "@/components/common/AttractionTopList.vue";

import ChinaHeatMapChart from "@/components/charts/ChinaHeatMapChart.vue";
import CityResourceBarChart from "@/components/charts/CityResourceBarChart.vue";
import CityQualityBubbleChart from "@/components/charts/CityQualityBubbleChart.vue";
import TrendLineChart from "@/components/charts/TrendLineChart.vue";

import {
  fetchCityHeatRanking,
  fetchCityHeatSummary,
  fetchCityHeatDetail,
  fetchProvinceHeatMap,
  fetchCityCommentTrend,
} from "@/api/analytics";

/**
 * 城市热度页（全国维度）
 * - 不再根据省份联动榜单（避免省份城市采集不全导致榜单“空/失真”）
 * - Top10/气泡等结构图均直接基于真实 API 返回结果构建
 */

const summary = reactive({
  cityCount: 0,
  hotSightCount: 0,
  totalComments: 0,
  avgHeat: 0,
});

type RankItem = {
  name: string;
  heat: number; // 0~100（用于排行榜展示）
  city_id?: string;
  province?: string | null;
  img?: string;
};

type HeatMapItem = { name: string; value: number };

// -----------------------------
// GeoJSON 名称适配（后端 -> china.json）
// -----------------------------
const MUNICIPALITY_CITY_TO_GEO: Record<string, string> = {
  北京: "北京市",
  上海: "上海市",
  天津: "天津市",
  重庆: "重庆市",
};

const REGION_TO_GEO: Record<string, string> = {
  内蒙古: "内蒙古自治区",
  广西: "广西壮族自治区",
  西藏: "西藏自治区",
  宁夏: "宁夏回族自治区",
  新疆: "新疆维吾尔自治区",
  香港: "香港特别行政区",
  澳门: "澳门特别行政区",
};

const GEO_TO_REGION: Record<string, string> = Object.fromEntries(
  Object.entries(REGION_TO_GEO).map(([k, v]) => [v, k])
);

function normalizeGeoProvinceName(province: string | null | undefined): string {
  if (!province) return "未知";
  const p = province.trim();
  if (REGION_TO_GEO[p]) return REGION_TO_GEO[p];
  if (p.endsWith("省") || p.endsWith("市") || p.endsWith("自治区") || p.endsWith("特别行政区")) return p;
  return `${p}省`;
}

function normalizeGeoMapData(
  raw: HeatMapItem[],
  citySummary: Array<{ city_name: string; province?: string | null; hot_index: number }>
): HeatMapItem[] {
  const muniSet = new Set(Object.keys(MUNICIPALITY_CITY_TO_GEO));
  const agg = new Map<string, number>();

  for (const item of raw) {
    const key = normalizeGeoProvinceName(item.name);
    agg.set(key, (agg.get(key) || 0) + Number(item.value || 0));
  }

  // 修正“直辖市”类
  for (const c of citySummary) {
    const city = (c.city_name || "").trim();
    const prov = (c.province || "").trim();

    if (!muniSet.has(city)) continue;
    const geoName = MUNICIPALITY_CITY_TO_GEO[city];

    if (agg.has(geoName)) continue;

    // 后端通常给直辖市 province=直辖市 / 或 city_name 自身
    if (prov === "直辖市" || prov === city || prov === "") {
      agg.set(geoName, Number(c.hot_index || 0));
    }
  }

  return Array.from(agg.entries()).map(([name, value]) => ({ name, value }));
}

// -----------------------------
// State
// -----------------------------
const heatMapData = ref<HeatMapItem[]>([]);
const nationalCitiesCache = ref<any[]>([]);

const rankList = ref<RankItem[]>([]);
const resourceTop10 = ref<any[]>([]);
const qualityItems = ref<any[]>([]);

const selectedCity = ref({
  name: "",
  heat: 0,
  hotSights: 0,
  comments: 0,
  img: "",
  topSights: [] as Array<{ name: string; heat: number; score: number; comments: number; address?: string; img?: string }>,
  trend: [] as Array<{ month: string; value: number }>,
});

// -----------------------------
// Normalizers (View -> Charts)
// 统一在 View 层做字段映射与单位换算，组件层只负责渲染 props.items
// -----------------------------
function toNum(v: any, fallback = 0): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function round(v: number, digits = 2): number {
  const p = Math.pow(10, digits);
  return Math.round(v * p) / p;
}

function calcHotIndex100(c: any): number {
  // 后端可能返回 hot_index_100 (0~100) 或 hot_index (0~1)
  const v100 = typeof c?.hot_index_100 === "number" ? c.hot_index_100 : toNum(c?.hot_index, 0) * 100;
  return round(toNum(v100, 0), 2);
}

// -----------------------------
// Loaders
// -----------------------------
async function loadCityHeatOverview() {
  // 1) 城市热度榜单（全国）
  // 为保证 Top10/气泡图稳定，这里拉大一些 limit
  const cities = await fetchCityHeatSummary({ limit: 200, sort: "hot_index_100" });
  nationalCitiesCache.value = Array.isArray(cities) ? cities : [];

  // Summary（全国）
  summary.cityCount = nationalCitiesCache.value.length;
  summary.hotSightCount = nationalCitiesCache.value.reduce((sum: number, c: any) => sum + (c.sight_count ?? 0), 0);
  summary.totalComments = nationalCitiesCache.value.reduce((sum: number, c: any) => sum + (c.comment_sum ?? 0), 0);

  const heatAvg100 = nationalCitiesCache.value.length
    ? nationalCitiesCache.value.reduce(
        (s: number, c: any) => s + (typeof c.hot_index_100 === "number" ? c.hot_index_100 : (c.hot_index ?? 0) * 100),
        0
      ) / nationalCitiesCache.value.length
    : 0;
  summary.avgHeat = Number(heatAvg100.toFixed(2));

  // RankList（全国Top10）
  rankList.value = nationalCitiesCache.value.slice(0, 10).map((c: any) => {
    const v100 = typeof c.hot_index_100 === "number" ? c.hot_index_100 : (c.hot_index ?? 0) * 100;
    return {
      name: c.city_name,
      heat: Number(v100.toFixed(2)),
      city_id: c.city_id,
      province: c.province ?? null,
    };
  });

  // 资源对比（全国Top10）
  // avgHeat 使用 heat_avg 原值（通常 0~10），避免误放大。
  resourceTop10.value = nationalCitiesCache.value.slice(0, 10).map((c: any) => ({
    name: c.city_name,
    hotSights: c.sight_count ?? 0,
    comments: c.comment_sum ?? 0,
    avgHeat: Number((c.heat_avg ?? 0).toFixed(2)),
  }));

  // 质量气泡（全国Top20）
  // 统一在这里做字段映射与单位换算：
  // - X 轴：heat_avg（平均热度，原始值）
  // - Y 轴：comment_k（点评量“千”）
  // - 气泡大小：sight_count（景点数）
  // - Tooltip：score_avg / hot_index_100
  // 注意：组件层不再做任何除法/兜底/兼容，避免字段冲突。
  qualityItems.value = nationalCitiesCache.value.slice(0, 20).map((c: any) => {
    const commentSum = toNum(c?.comment_sum, 0);
    return {
      city_id: c?.city_id,
      province: c?.province ?? null,

      // 组件展示字段（统一 snake_case，避免与其它组件的 camelCase 冲突）
      name: c?.city_name,
      heat_avg: round(toNum(c?.heat_avg, 0), 2),
      comment_k: round(commentSum / 1000, 1),
      sight_count: toNum(c?.sight_count, 0),
      score_avg: round(toNum(c?.score_avg, 0), 2),
      hot_index_100: calcHotIndex100(c),

      // 原始值（可选，便于调试/扩展）
      comment_sum: commentSum,
      heat_sum: toNum(c?.heat_sum, 0),
    };
  });

  // 默认选中：全国榜第 1
  if (nationalCitiesCache.value.length) {
    const c0: any = nationalCitiesCache.value[0];
    const v100 = typeof c0.hot_index_100 === "number" ? c0.hot_index_100 : (c0.hot_index ?? 0) * 100;

    selectedCity.value = {
      ...selectedCity.value,
      name: c0.city_name,
      heat: Number(v100.toFixed(2)),
      hotSights: c0.sight_count ?? 0,
      comments: c0.comment_sum ?? 0,
      img: "",
      topSights: [],
      trend: [],
    };

    // 详情：Top10 景点
    try {
      const detail: any = await fetchCityHeatDetail(c0.city_id);
      const top = Array.isArray(detail?.top_sights) ? detail.top_sights : [];
      selectedCity.value.topSights = top.slice(0, 10).map((s: any) => ({
        name: s.name,
        heat: Number((s.heat_score ?? s.heat ?? 0).toFixed(2)),
        score: Number((s.score ?? 0).toFixed(2)),
        comments: Number(s.comment_count_all ?? s.comments ?? 0),
        address: s.address,
        img: s.cover_img ?? s.img,
      }));
    } catch (e) {
      // ignore
    }
  }

  // 2) 省级热力图（用于地图展示；榜单仍为全国维度）
  let rawMap: any[] = [];
  try {
    rawMap = await fetchProvinceHeatMap({ metric: "hot_index_100" as any });
  } catch (e) {
    rawMap = await fetchProvinceHeatMap({ metric: "hot_index" as any });
  }

  const normalized = normalizeGeoMapData(
    rawMap,
    nationalCitiesCache.value.map((c: any) => ({
      city_name: c.city_name,
      province: c.province ?? null,
      hot_index: c.hot_index ?? 0,
    }))
  );

  heatMapData.value = normalized.map((it) => {
    const v = Number(it.value ?? 0);
    const v100 = v > 1 ? v : v * 100;
    return { name: it.name, value: Number(v100.toFixed(2)) };
  });
}

// -----------------------------
// Interactions
// -----------------------------
async function handleCitySelect(cityName: string) {
  // 右侧榜单 click：查看城市详情
  const city =
    rankList.value.find((c) => c.name === cityName) ||
    nationalCitiesCache.value.find((c: any) => c.city_name === cityName);

  const cityId = (city as any)?.city_id;
  if (!cityId) return;

  selectedCity.value = { ...selectedCity.value, name: cityName };

  // 1) 城市详情（Top10 景点）
  try {
    const detail: any = await fetchCityHeatDetail(cityId);
    const top = Array.isArray(detail?.top_sights) ? detail.top_sights : [];

    selectedCity.value = {
      ...selectedCity.value,
      name: cityName,
      topSights: top.slice(0, 10).map((s: any) => ({
        name: s.name,
        heat: Number((s.heat_score ?? s.heat ?? 0).toFixed(2)),
        score: Number((s.score ?? 0).toFixed(2)),
        comments: Number(s.comment_count_all ?? s.comments ?? 0),
        address: s.address,
        img: s.cover_img ?? s.img,
      })),
    };
  } catch (e) {
    // ignore
  }

  // 2) 趋势（按月）
  try {
    const trendRes = await fetchCityCommentTrend(cityId, { granularity: "month", months: 12 });
    selectedCity.value.trend = trendRes.items.map((it: any) => ({
      month: it.date,
      value: it.comment_count,
    }));
  } catch (e) {
    selectedCity.value.trend = [];
  }
}

function onViewTrend() {
  // 预留：跳转到趋势页 / 打开弹窗
}

onMounted(() => {
  loadCityHeatOverview();
});
</script>