// 清理定时器（轮询）
onBeforeUnmount(() => {
  if (crawlPollTimer) {
    window.clearInterval(crawlPollTimer);
    crawlPollTimer = null;
  }
});
<template>
  <div class="flex flex-col h-screen overflow-hidden bg-gray-100 font-inter text-gray-700">
    <PageHeader
      title="景点评论分析"
      desc="按省份/城市筛选热门景点，支持评论抓取、分页浏览与情感分析（情绪分布/词云/高价值评论）。"
    />

    <FilterBar
      :provinces="provinceOptions"
      :cities="cityOptions"
      v-model:province="filters.province"
      v-model:city="filters.city"
      v-model:keyword="filters.keyword"
      v-model:sortBy="filters.sortBy"
      @search="onSearch"
      @reset="onReset"
    />

    <div class="flex-1 flex overflow-hidden min-h-0">
      <SpotList
        class="w-1/3 h-full overflow-y-auto min-h-0"
        :keyword="filters.keyword"
        :searchResults="searchResults"
        :hotList="hotList"
        :activeSpotId="selectedSpot?.id ?? null"
        @select="onSelectSpot"
      />

      <SpotDetailPanel
        class="w-2/3 h-full overflow-y-auto min-h-0"
        :spot="selectedSpot"
        :images="selectedImages"
        :storedCount="storedCount"
        :targetCount="targetCount"
        :isFetching="isFetching"
        :progress="fetchProgress"
        :comments="comments"
        :commentTotal="commentTotal"
        :commentPage="commentPage"
        :commentPageSize="commentPageSize"
        :commentSort="commentSort"
        @fetch-comments="onFetchComments"
        @update:commentPage="(p) => (commentPage = p)"
        @update:commentPageSize="(s) => (commentPageSize = s)"
        @update:commentSort="(v) => (commentSort = v)"
        @preview-image="openPreview"
        @open-analysis="openAnalysis"
      />
    </div>

    <CommentAnalysisModal
      :visible="analysisVisible"
      :spot="selectedSpot"
      :sampleCount="storedCount"
      :analysisTime="analysisTime"
      :modelVersion="modelVersion"
      :loading="analysisLoading"
      :insufficient="storedCount < 50"
      :emotionData="emotionData"
      :wordcloudPositive="wordcloudPositive"
      :wordcloudNegative="wordcloudNegative"
      :wordcloudMode="wordcloudMode"
      :highValueComments="highValueComments"
      @close="analysisVisible = false"
      @reanalyze="runAnalysis"
      @export="exportAnalysis"
      @toggle-wordcloud="(m) => (wordcloudMode = m)"
      @fetch-more="onFetchComments"
    />

    <ImagePreviewModal
      :visible="previewVisible"
      :url="previewUrl"
      @close="previewVisible = false"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from "vue";

import PageHeader from "@/components/common/PageHeader.vue";
import FilterBar from "@/components/common/FilterBar.vue";
import SpotList from "@/components/common/SpotList.vue";
import SpotDetailPanel from "@/components/common/SpotDetailPanel.vue";
import CommentAnalysisModal from "@/components/common/CommentAnalysisModal.vue";
import ImagePreviewModal from "@/components/common/ImagePreviewModal.vue";

import commentApi, {
  AnalyzeOut,
  CityOut,
  CommentItemOut,
  CommentPageOut,
  SightDetailOut,
  SightListItemOut,
  CrawlStartOut,
  CrawlStatusOut,
} from "@/api/comment";

type Option = { label: string; value: string };
type Spot = {
  id: number;
  ctripId?: number;
  name: string;
  province: string;
  city: string;
  heat: number; // 使用 heat_score（原始值）
  score: number;
  commentCount: number;
  coverUrl?: string;
  intro?: string;
  info?: { address?: string };
  images?: string[];
};

type CommentItem = {
  id: number;
  userName: string;
  userScore: number;
  commentDate: string;
  addressIp?: string;
  content: string;
  imgUrls?: string[];
  sentimentLabel?: string;
};

const provinceOptions = ref<Option[]>([{ label: "全部/请选择", value: "" }]);
const cityOptions = ref<Option[]>([{ label: "全部/请选择", value: "" }]);

const filters = reactive({
  province: "",
  city: "", // city_id
  keyword: "",
  sortBy: "heat_desc", // heat_desc | score_desc | comment_desc
});

const hotList = ref<Spot[]>([]);
const searchResults = ref<Spot[]>([]);
const selectedSpot = ref<Spot | null>(null);

const selectedImages = computed(() => selectedSpot.value?.images ?? []);

const storedCount = ref<number>(0);
const targetCount = ref<number>(0);

const isFetching = ref(false);
const fetchProgress = ref(0);
// Crawl job state (spider progress via backend)
const crawlJobId = ref<string | null>(null);
const crawlLatestLine = ref<string>("");
const crawlStatus = ref<"" | "running" | "success" | "failed">("");
let crawlPollTimer: number | null = null;

// Parse spider output totals to drive a REAL progress bar
function parseSpiderTotals(line: string): {
  totalCrawled?: number;
  totalInserted?: number;
  totalSkipped?: number;
  page?: number;
  tag?: string;
} {
  if (!line) return {};

  // Example:
  // [Spider] 全部 Page 267: crawled=10, inserted=2, skipped=8 | total_crawled=2670, total_inserted=200, total_skipped=2470
  const out: any = {};

  const tagMatch = line.match(/\[Spider\]\s*([^\s]+)\s*Page\s*(\d+)/);
  if (tagMatch) {
    out.tag = tagMatch[1];
    out.page = Number(tagMatch[2]);
  }

  const totals = line.match(/total_crawled=(\d+)\s*,\s*total_inserted=(\d+)\s*,\s*total_skipped=(\d+)/);
  if (totals) {
    out.totalCrawled = Number(totals[1]);
    out.totalInserted = Number(totals[2]);
    out.totalSkipped = Number(totals[3]);
  }

  return out;
}

function computeProgressPercent(totalCrawled: number | undefined, expected: number): number {
  if (!expected || expected <= 0) return 0;
  if (!totalCrawled || totalCrawled <= 0) return 1;

  // If already beyond expected, show “almost done” while still running
  if (totalCrawled >= expected) return 99;

  const p = Math.floor((totalCrawled / expected) * 100);
  return Math.max(1, Math.min(99, p));
}

const comments = ref<CommentItem[]>([]);
const commentTotal = ref(0);
const commentPage = ref(1);
const commentPageSize = ref(10);
const commentSort = ref<"date_desc" | "date_asc" | "score_desc" | "score_asc">("date_desc");

// 分析弹窗
const analysisVisible = ref(false);
const analysisLoading = ref(false);
const analysisTime = ref("");
const modelVersion = ref("V2.1.0");
const emotionData = ref<{ name: string; value: number }[]>([]);
// 后端返回词云词条数组（word + weight）
const wordcloudMode = ref<"pos" | "neg">("pos");
const wordcloudPositive = ref<{ word: string; weight: number }[]>([]);
const wordcloudNegative = ref<{ word: string; weight: number }[]>([]);
const highValueComments = ref<
  { sentiment: "正向" | "中性" | "负向"; score: number; weight: number; text: string }[]
>([]);

// 图片预览
const previewVisible = ref(false);
const previewUrl = ref("");

function openPreview(url: string) {
  previewUrl.value = url;
  previewVisible.value = true;
}

function mapSightToSpot(x: SightListItemOut): Spot {
  return {
    id: x.sight_id,
    ctripId: (x as any).ctrip_id ?? undefined,
    name: x.name,
    province: x.province ?? "",
    city: x.city_name ?? "",
    heat: Number(x.heat_score ?? 0),
    score: Number(x.score ?? 0),
    commentCount: Number(x.comment_count_all ?? 0),
    coverUrl: x.cover_img ?? undefined,
    intro: undefined,
    info: {},
    images: Array.isArray(x.images) ? x.images : [],
  };
}

function applyDetailToSelected(detail: SightDetailOut) {
  if (!selectedSpot.value) return;
  selectedSpot.value = {
    ...selectedSpot.value,
    id: detail.sight_id,
    ctripId: (detail as any).ctrip_id ?? selectedSpot.value.ctripId,
    name: detail.name,
    province: detail.province ?? selectedSpot.value.province,
    city: detail.city_name ?? selectedSpot.value.city,
    heat: Number(detail.heat_score ?? selectedSpot.value.heat),
    score: Number(detail.score ?? selectedSpot.value.score),
    commentCount: Number(detail.comment_count_all ?? selectedSpot.value.commentCount),
    intro: detail.intro ?? selectedSpot.value.intro,
    info: {
      address: detail.address ?? selectedSpot.value.info?.address,
    },
    images: Array.isArray(detail.images) ? detail.images : selectedSpot.value.images,
  };
}

function mapCommentToItem(x: CommentItemOut): CommentItem {
  return {
    id: x.id,
    userName: x.user_name ?? "匿名用户",
    userScore: Number(x.user_score ?? 0),
    commentDate: x.comment_date ? String(x.comment_date).slice(0, 10) : "",
    addressIp: x.address_ip ?? undefined,
    content: x.content ?? "",
    imgUrls: Array.isArray(x.img_urls) ? x.img_urls : [],
    sentimentLabel: x.sentiment_label ?? undefined,
  };
}

async function loadProvinces() {
  const data = await commentApi.getProvinces();
  const opts: Option[] = [{ label: "全部/请选择", value: "" }];
  for (const p of data) {
    if (p?.name) opts.push({ label: p.name, value: p.name });
  }
  provinceOptions.value = opts;
}

async function loadCitiesByProvince(province: string) {
  if (!province) {
    cityOptions.value = [{ label: "全部/请选择", value: "" }];
    return;
  }
  const cities: CityOut[] = await commentApi.getCities({ province });
  const opts: Option[] = [{ label: "全部/请选择", value: "" }];
  for (const c of cities) {
    opts.push({ label: c.city_name, value: c.city_id });
  }
  cityOptions.value = opts;
}

async function loadSightsTop10() {
  const res = await commentApi.getSights({
    province: filters.province || undefined,
    city_id: filters.city || undefined,
    keyword: filters.keyword || undefined,
    sort: (filters.sortBy as any) || "heat_desc",
    limit: 10,
  });

  // 后端已做 keyword 优先 + 补齐；这里保持一个热榜列表 + 可选搜索结果分组
  hotList.value = res.map(mapSightToSpot);

  const kw = filters.keyword.trim();
  if (kw) {
    searchResults.value = hotList.value.filter((x) => x.name.includes(kw)).slice(0, 5);
  } else {
    searchResults.value = [];
  }

  // 若当前选中景点不在列表里，清空详情
  if (selectedSpot.value && !hotList.value.some((x) => x.id === selectedSpot.value?.id)) {
    selectedSpot.value = null;
    comments.value = [];
    commentTotal.value = 0;
    storedCount.value = 0;
    targetCount.value = 0;
  }
}

async function loadComments() {
  if (!selectedSpot.value) return;
  const res: CommentPageOut = await commentApi.getSightComments({
    sightId: selectedSpot.value.id,
    ctripId: selectedSpot.value.ctripId,
    page: commentPage.value,
    page_size: commentPageSize.value,
    sort: commentSort.value,
  });
  commentTotal.value = res.total;
  comments.value = res.items.map(mapCommentToItem);

  // 用实际分页 total 作为已入库数量展示（更可靠）
  storedCount.value = res.total;
}

async function onSelectSpot(spot: Spot) {
  selectedSpot.value = spot;

  // 先拉详情（轮播图/简介等）
  try {
    const detail = await commentApi.getSightDetail(spot.id);
    applyDetailToSelected(detail);

    // Ensure ctripId is available for comments endpoint
    selectedSpot.value = {
      ...(selectedSpot.value as Spot),
      ctripId: (detail as any).ctrip_id ?? (selectedSpot.value as Spot).ctripId,
    };

    // 目标抓取量：min(3000, 总评论数)
    targetCount.value = Math.min(3000, Number(detail.comment_count_all ?? 0));
  } catch (e) {
    targetCount.value = Math.min(3000, spot.commentCount);
  }

  // 重置评论分页并加载评论
  commentPage.value = 1;
  commentPageSize.value = 10;
  commentSort.value = "date_desc";
  await loadComments();
}

async function onSearch() {
  // 省市联动：选省后刷新城市列表，并且如果当前 city 不在新列表里则清空
  await loadCitiesByProvince(filters.province);
  if (filters.city && !cityOptions.value.some((x) => x.value === filters.city)) {
    filters.city = "";
  }

  await loadSightsTop10();
}

function onReset() {
  filters.province = "";
  filters.city = "";
  filters.keyword = "";
  filters.sortBy = "heat_desc";

  cityOptions.value = [{ label: "全部/请选择", value: "" }];
  searchResults.value = [];

  selectedSpot.value = null;
  comments.value = [];
  commentTotal.value = 0;
  storedCount.value = 0;
  targetCount.value = 0;

  // 重新加载默认 Top10
  loadSightsTop10();
}

async function onFetchComments() {
  if (!selectedSpot.value) return;
  if (isFetching.value) return;

  // 结束上一次轮询（防止重复请求）
  if (crawlPollTimer) {
    window.clearInterval(crawlPollTimer);
    crawlPollTimer = null;
  }

  isFetching.value = true;
  fetchProgress.value = 1;
  crawlLatestLine.value = "";
  crawlStatus.value = "running";

  try {
    // sightId 这里优先使用 ctrip_id（comments 表的 sight_id 即 ctrip_id）
    const realId = typeof selectedSpot.value.ctripId === "number" ? selectedSpot.value.ctripId : selectedSpot.value.id;

    const startRes: CrawlStartOut = await commentApi.startCrawlJob(
      selectedSpot.value.id,
      { latest: false, headless: true },
      realId
    );

    crawlJobId.value = startRes.job_id;

    // 轮询爬虫任务状态（只轮询 job 状态，不再疯狂刷 comments 列表）
    crawlPollTimer = window.setInterval(async () => {
      if (!crawlJobId.value) return;

      try {
        const st: CrawlStatusOut = await commentApi.getCrawlJobStatus(crawlJobId.value);
        crawlStatus.value = st.status;
        crawlLatestLine.value = st.latest_line || "";

        // 控制台输出一行最新进度（方便你调试确认是否真的在爬）
        if (crawlLatestLine.value) {
          // eslint-disable-next-line no-console
          console.log(crawlLatestLine.value);
        }

        // ✅ Real progress: parse total_crawled from latest_line and map to targetCount (default 3000)
        const totals = parseSpiderTotals(crawlLatestLine.value);
        const expected = targetCount.value || 3000;
        if (typeof totals.totalCrawled === "number") {
          fetchProgress.value = computeProgressPercent(totals.totalCrawled, expected);
        } else {
          // spider may not have produced totals yet
          fetchProgress.value = Math.max(fetchProgress.value, 1);
        }

        if (st.status === "running") {
          // keep polling while running; progress already updated from latest_line
          return;
        }

        // 任务结束：停止轮询
        if (crawlPollTimer) {
          window.clearInterval(crawlPollTimer);
          crawlPollTimer = null;
        }

        if (st.status === "success") {
          fetchProgress.value = 100;
          crawlLatestLine.value = crawlLatestLine.value || "[Spider] 已完成";
          isFetching.value = false;
          // 任务完成后再刷新一次评论列表即可（避免无限 GET）
          await loadComments();
          return;
        }

        // failed
        fetchProgress.value = 0;
        isFetching.value = false;
        // eslint-disable-next-line no-console
        console.error("[SpiderJob] failed:", st.error || "unknown");
      } catch (err) {
        // 轮询中偶发失败不直接中断，继续下一次
      }
    }, 1200);
  } catch (e) {
    isFetching.value = false;
    fetchProgress.value = 0;
    crawlStatus.value = "failed";
  }
}

function openAnalysis() {
  if (!selectedSpot.value) return;
  analysisVisible.value = true;
  runAnalysis();
}

async function runAnalysis() {
  if (!selectedSpot.value) return;

  analysisLoading.value = true;
  // 默认先用本地计算的北京时间（后端若返回 analysis_time 再覆盖）
  const now = new Date();
  const bj = new Date(now.getTime() + 8 * 60 * 60 * 1000);
  analysisTime.value = bj.toISOString().slice(0, 16).replace("T", " ");

  try {
    const res: AnalyzeOut = await commentApi.analyzeSightComments(
      selectedSpot.value.id,
      {
        max_samples: 3000,
        min_samples: 50,
      }
    );

    // 优先使用后端返回的北京时间（如果后端暂未提供该字段，则保持前端计算值）
    const backendTime = (res as any).analysis_time || (res as any).analysisTime;
    if (backendTime) {
      analysisTime.value = String(backendTime).slice(0, 16).replace("T", " ");
    }

    const backendVersion = (res as any).model_version || (res as any).modelVersion;
    if (backendVersion) {
      modelVersion.value = String(backendVersion);
    }

    const dist = res.emotion_dist;
    emotionData.value = [
      { name: "正向", value: dist.positive },
      { name: "中性", value: dist.neutral },
      { name: "负向", value: dist.negative },
    ];

    // 词云词条
    wordcloudPositive.value = Array.isArray((res as any).wordcloud_positive)
      ? (res as any).wordcloud_positive
      : [];
    wordcloudNegative.value = Array.isArray((res as any).wordcloud_negative)
      ? (res as any).wordcloud_negative
      : [];

    // 若负向词云为空，自动切回正向
    if (wordcloudMode.value === "neg" && wordcloudNegative.value.length === 0) {
      wordcloudMode.value = "pos";
    }

    // 高价值评论：用后端返回的 top 评论（weight 使用一个简单归一化占位）
    const hv = res.high_value_comments || [];
    const maxScore = Math.max(...hv.map((x) => Number(x.user_score ?? 0)), 1);
    highValueComments.value = hv.slice(0, 20).map((x) => {
      const s = Number(x.user_score ?? 0);
      const lab = (x.sentiment_label || "Neutral").toLowerCase();
      const sentiment = lab.includes("pos")
        ? "正向"
        : lab.includes("neg")
        ? "负向"
        : "中性";
      return {
        sentiment,
        score: s,
        weight: Number((s / maxScore).toFixed(2)),
        text: x.content,
      };
    });
  } catch (e) {
    emotionData.value = [];
    highValueComments.value = [];
    wordcloudPositive.value = [];
    wordcloudNegative.value = [];
  } finally {
    analysisLoading.value = false;
  }
}

function exportAnalysis() {
  alert("导出功能待接入（可导出 JSON 或图表截图）");
}

// 初始化加载
onMounted(async () => {
  await loadProvinces();
  await loadSightsTop10();
});

// 省份变化：联动城市列表 + 清空 city
watch(
  () => filters.province,
  async (p) => {
    filters.city = "";
    await loadCitiesByProvince(p);
  }
);

// 评论分页/排序变更：自动刷新
watch([() => commentPage.value, () => commentPageSize.value, () => commentSort.value], async () => {
  if (!selectedSpot.value) return;
  await loadComments();
});
</script>