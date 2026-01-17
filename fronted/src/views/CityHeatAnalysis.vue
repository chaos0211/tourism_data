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
          desc="热度值越高颜色越深，点击城市可查看城市详情"
        />
        <ChinaHeatMapChart
          class="mt-4"
          :data="heatMapData"
          @select="handleCitySelect"
        />
      </div>

      <div class="bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="城市热度排行榜"
          desc="按综合热度指数排序（可扩展：按高热度景点数/评论量/平均评分排序）"
        />
        <CityRankList
          class="mt-4"
          :items="rankList"
          @select="handleCitySelect"
        />
      </div>
    </div>

    <!-- 结构分析：柱状 + 气泡 -->
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div class="bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="城市旅游资源对比"
          desc="Top10 城市：高热度景点数量 / 评论总量 / 平均热度（可切换）"
        />
        <CityResourceBarChart class="mt-4" :items="resourceTop10" />
      </div>

      <div class="bg-white rounded-xl shadow p-5">
        <SectionHeader
          title="城市旅游质量分析"
          desc="评论量 vs 平均评分；气泡大小=景点数量（用于识别“体量大但一般/体量不大但精品密集”）"
        />
        <CityQualityBubbleChart class="mt-4" :items="qualityItems" />
      </div>
    </div>

    <!-- 城市深度剖析 -->
    <div class="bg-white rounded-xl shadow p-5">
      <SelectedCityHeader
        :city="selectedCity"
        @view-trend="onViewTrend"
      />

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
            <!-- 可选：趋势图 -->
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
  fetchCityHeatSummary,
  fetchProvinceHeatMap,
  fetchCityCommentTrend,
} from "@/api/analytics";

/** 先用 mock：后面你把这里换成 API 返回即可 */
const summary = reactive({
  cityCount: 0,
  hotSightCount: 0,
  totalComments: 0,
  avgHeat: 0,
});

type RankItem = { name: string; heat: number; city_id?: string; img?: string };
type HeatMapItem = { name: string; value: number };

// -----------------------------
// GeoJSON 名称适配（后端 -> china.json）
// ECharts 地图按 name 精确匹配；你的 china.json 省级 name 形如："北京市"、"湖北省"、"内蒙古自治区"…
// 但后端/DB 中可能是："湖北"、"直辖市" 等，需要在前端做一次规范化。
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

function normalizeGeoProvinceName(province: string | null | undefined): string {
  if (!province) return "未知";
  const p = province.trim();
  if (REGION_TO_GEO[p]) return REGION_TO_GEO[p];

  // 已经是 geojson 风格（带后缀）则直接返回
  if (p.endsWith("省") || p.endsWith("市") || p.endsWith("自治区") || p.endsWith("特别行政区")) return p;

  // 常规省份："湖北" -> "湖北省"
  // 直辖市这种在 DB 里可能是 "直辖市"，此处不处理（需要靠城市名推断）
  return `${p}省`;
}

function normalizeGeoMapData(
  raw: HeatMapItem[],
  citySummary: Array<{ city_name: string; province?: string | null; hot_index: number }>
): HeatMapItem[] {
  // 1) 先做一份 city -> geo 的映射（用于处理 province=直辖市 的情况）
  const muniSet = new Set(Object.keys(MUNICIPALITY_CITY_TO_GEO));

  // 2) 汇总：将后端传来的 name(省份) 做规范化，并合并同省份 value
  const agg = new Map<string, number>();

  for (const item of raw) {
    const key = normalizeGeoProvinceName(item.name);
    agg.set(key, (agg.get(key) || 0) + Number(item.value || 0));
  }

  // 3) 修正“直辖市”这类：后端/DB 可能没法按省份输出（或输出为 "直辖市" / "市"），
  // 我们在前端用城市榜单反推到 "北京市" 等，并把它们单独聚合到对应 geo 名称。
  for (const c of citySummary) {
    const city = (c.city_name || "").trim();
    const prov = (c.province || "").trim();

    if (!muniSet.has(city)) continue;

    const geoName = MUNICIPALITY_CITY_TO_GEO[city];

    // 若后端已经返回了该直辖市（例如 name=北京市），则不再二次累加，避免双算
    if (agg.has(geoName)) continue;

    // DB 若给 province=直辖市（你的情况），用 city_name 映射到 geo
    if (prov === "直辖市") {
      agg.set(geoName, Number(c.hot_index || 0));
      continue;
    }

    // 有些库会把省份写成 "北京"（没带 市），也兜底修正
    if (prov === city || prov === "") {
      agg.set(geoName, Number(c.hot_index || 0));
    }
  }

  return Array.from(agg.entries()).map(([name, value]) => ({ name, value }));
}

function toVisualMap100(items: HeatMapItem[]): HeatMapItem[] {
  if (!items.length) return items;

  return items.map(i => {
    const v = typeof i.value === "number" ? i.value : parseFloat(String(i.value));
    const raw = Number.isFinite(v) ? v : 0;
    // 统一将 0~1（或 0.2~0.5）映射到 0~100，避免 min-max 拉伸导致数值失真
    return { ...i, value: raw * 100 };
  });
}

const heatMapData = ref<HeatMapItem[]>([]);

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

async function loadCityHeatOverview() {
  // 1. 城市榜单
  const cities = await fetchCityHeatSummary({ limit: 50, sort: "hot_index" });

  // summary 指标
  summary.cityCount = cities.length;
  summary.hotSightCount = cities.reduce((sum, c) => sum + c.sight_count, 0);
  summary.totalComments = cities.reduce((sum, c) => sum + c.comment_sum, 0);
  summary.avgHeat = cities.length
    ? Number((cities.reduce((s, c) => s + c.heat_avg, 0) / cities.length).toFixed(2))
    : 0;

  // 排行榜（右侧，只显示前 5 名）
  rankList.value = cities
    .slice(0, 5)
    .map(c => ({
      name: c.city_name,
      heat: Number(c.hot_index.toFixed(3)),
      city_id: c.city_id,
    }));

  // Top10 资源对比（真实数据）
  resourceTop10.value = cities
    .slice(0, 10)
    .map(c => ({
      name: c.city_name,
      hotSights: c.sight_count,
      comments: c.comment_sum,
      avgHeat: Number((c.heat_avg ?? 0).toFixed(2)),
    }));

  // 城市质量分析（真实数据）
  qualityItems.value = cities
    .slice(0, 20)
    .map(c => ({
      name: c.city_name,
      comments: c.comment_sum,
      avgScore: Number((c.score_avg ?? 0).toFixed(2)),
      sights: c.sight_count,
    }));

  // 默认选中第一个城市（用真实数据填充右下详情头部）
  if (cities.length) {
    const c0 = cities[0];
    selectedCity.value = {
      ...selectedCity.value,
      name: c0.city_name,
      heat: Number(c0.hot_index.toFixed(3)),
      hotSights: c0.sight_count,
      comments: c0.comment_sum,
      // 若后端未来提供 city image，可在此赋值
      img: "",
      // 若后端提供 top_sights，可在此映射；否则保持空列表
      topSights: Array.isArray((c0 as any).top_sights)
        ? (c0 as any).top_sights.map((s: any) => ({
            name: s.name,
            heat: Number((s.heat_score ?? s.heat ?? 0).toFixed(2)),
            score: Number((s.score ?? 0).toFixed(2)),
            comments: Number(s.comment_count_all ?? s.comments ?? 0),
            address: s.address,
            img: s.img,
          }))
        : [],
      trend: [],
    };
  }

  // 2. 地图热力
  const rawMap = await fetchProvinceHeatMap({ metric: "hot_index" });

  // 将后端返回的省份名规范化到 china.json 的 name（例如 湖北 -> 湖北省；直辖市 -> 北京市/上海市...）
  const normalized = normalizeGeoMapData(
    rawMap,
    cities.map(c => ({ city_name: c.city_name, province: c.province ?? null, hot_index: c.hot_index }))
  );

  // ECharts visualMap 是 0-100，这里直接用后端值 * 100，避免 min-max 拉伸导致数值失真
  heatMapData.value = toVisualMap100(normalized);
}

async function handleCitySelect(cityName: string) {
  // 根据城市名反查 city_id
  const city = rankList.value.find(c => c.name === cityName);
  if (!city) return;

  selectedCity.value = { ...selectedCity.value, name: cityName };

  // 用 city_id 请求趋势（更可靠）
  const cityId = city.city_id ?? cityName;
  try {
    const trendRes = await fetchCityCommentTrend(cityId, { granularity: "month", months: 12 });
    selectedCity.value.trend = trendRes.items.map(it => ({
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