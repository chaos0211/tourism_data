<!-- frontend/src/views/CityHeatAnalysis.vue -->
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

      <div class="grid grid-cols-1 lg:grid-cols-3 gap-8 mt-6">
        <div class="lg:col-span-1">
          <h3 class="text-lg font-bold mb-4">高热度景点 Top10</h3>
          <AttractionTopList :items="selectedCity.topSights" />
        </div>

        <div class="lg:col-span-2">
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
import { reactive, ref } from "vue";
import MetricCard from "@/components/common/MetricCard.vue";
import SectionHeader from "@/components/common/SectionHeader.vue";
import CityRankList from "@/components/common/CityRankList.vue";
import SelectedCityHeader from "@/components/common/SelectedCityHeader.vue";
import AttractionTopList from "@/components/common/AttractionTopList.vue";

import ChinaHeatMapChart from "@/components/charts/ChinaHeatMapChart.vue";
import CityResourceBarChart from "@/components/charts/CityResourceBarChart.vue";
import CityQualityBubbleChart from "@/components/charts/CityQualityBubbleChart.vue";
import TrendLineChart from "@/components/charts/TrendLineChart.vue";

/** 先用 mock：后面你把这里换成 API 返回即可 */
const summary = reactive({
  cityCount: 120,
  hotSightCount: 4820,
  totalComments: 18600000,
  avgHeat: 63.4,
});

type RankItem = { name: string; heat: number; img?: string };
type HeatMapItem = { name: string; value: number };

const heatMapData = ref<HeatMapItem[]>([
  { name: "北京", value: 96.8 },
  { name: "上海", value: 92.4 },
  { name: "广州", value: 88.1 },
  { name: "深圳", value: 85.6 },
  { name: "杭州", value: 84.9 },
]);

const rankList = ref<RankItem[]>([
  { name: "北京", heat: 96.8 },
  { name: "上海", heat: 92.4 },
  { name: "广州", heat: 88.1 },
  { name: "深圳", heat: 85.6 },
  { name: "杭州", heat: 84.9 },
]);

const resourceTop10 = ref([
  { name: "北京", hotSights: 86, comments: 2400000, avgHeat: 90.1 },
  { name: "上海", hotSights: 74, comments: 1800000, avgHeat: 88.3 },
]);

const qualityItems = ref([
  { name: "北京", comments: 2400000, avgScore: 4.72, sights: 860 },
  { name: "杭州", comments: 900000, avgScore: 4.78, sights: 520 },
]);

const selectedCity = ref({
  name: "北京",
  heat: 96.8,
  hotSights: 86,
  comments: 2400000,
  img: "",
  topSights: [
    { name: "故宫博物院", heat: 98.7, score: 4.9, comments: 124500, address: "东城区景山前街4号", img: "" },
  ],
  trend: [
    { month: "2025-01", value: 62 },
    { month: "2025-02", value: 58 },
    { month: "2025-03", value: 71 },
  ],
});

function handleCitySelect(cityName: string) {
  // 这里后续接：按 cityName 调 API 拉“城市详情 + Top景点 + 趋势”
  selectedCity.value = { ...selectedCity.value, name: cityName };
}

function onViewTrend() {
  // 预留：跳转到趋势页 / 打开弹窗
}

</script>