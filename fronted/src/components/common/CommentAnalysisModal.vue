<template>
  <div v-if="visible" class="modal-mask fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
    <div
      class="w-full max-w-5xl max-h-[90vh] flex flex-col rounded-2xl bg-white/95 shadow-2xl ring-1 ring-black/5 border border-slate-200 overflow-hidden"
    >
      <div class="p-4 border-b border-slate-200 flex justify-between items-center bg-gradient-to-r from-slate-50 to-white">
        <h3 class="text-xl font-semibold text-slate-800 tracking-tight">评论情感与文本分析</h3>
        <button class="text-slate-500 hover:text-slate-700 transition-colors" @click="$emit('close')">
          <i class="fas fa-times text-xl"></i>
        </button>
      </div>

      <div class="flex-1 overflow-y-auto p-6 bg-slate-50/60">
        <div class="mb-6 p-4 bg-white rounded-xl border border-slate-200">
          <div class="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div>
              <h4 class="text-sm font-medium text-slate-500">景点名称</h4>
              <p class="font-semibold text-slate-900">{{ spot?.name || "-" }}</p>
            </div>
            <div>
              <h4 class="text-sm font-medium text-slate-500">评论样本数量</h4>
              <p class="font-semibold text-slate-900">{{ sampleCount.toLocaleString() }} 条</p>
            </div>
            <div>
              <h4 class="text-sm font-medium text-slate-500">分析时间</h4>
              <p class="font-semibold text-slate-900">{{ analysisTime || "-" }}</p>
            </div>
            <div>
              <h4 class="text-sm font-medium text-slate-500">模型版本</h4>
              <p class="font-semibold text-slate-900">{{ modelVersion }}</p>
            </div>
          </div>
        </div>

        <div v-if="loading" class="mb-6 p-4 bg-blue-50 border border-blue-200 rounded-lg">
          <div class="flex items-start">
            <div class="flex-shrink-0">
              <i class="fas fa-spinner fa-spin text-primary text-xl"></i>
            </div>
            <div class="ml-3">
              <h3 class="text-sm font-medium text-blue-800">分析进行中</h3>
              <div class="mt-2 text-sm text-blue-700">
                <p>正在准备样本数据并进行模型推理，请稍候...</p>
                <div class="mt-2 w-full bg-blue-100 rounded-full h-2">
                  <div class="bg-primary h-2 rounded-full" style="width: 55%"></div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="insufficient" class="mb-6 p-4 bg-orange-50 border border-orange-200 rounded-lg">
          <div class="flex">
            <div class="flex-shrink-0">
              <i class="fas fa-exclamation-triangle text-orange-500"></i>
            </div>
            <div class="ml-3">
              <h3 class="text-sm font-medium text-orange-800">样本数量不足</h3>
              <div class="mt-2 text-sm text-orange-700">
                <p>当前评论样本数量不足50条，可能影响分析结果准确性。建议先抓取更多评论。</p>
                <button class="mt-3 text-primary hover:text-primary/80 font-medium" @click="$emit('fetch-more')">
                  <i class="fas fa-download mr-1"></i> 获取更多评论
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-8">
          <div class="card p-5 rounded-xl bg-white border border-slate-200 shadow-sm">
            <div class="flex items-center justify-between mb-4">
              <h4 class="text-lg font-semibold text-gray-800">情绪分布</h4>

              <!-- Recommendation badge -->
              <span
                v-if="recommendationBadge"
                class="inline-flex items-center px-3 py-1 rounded-full text-xs font-semibold ring-1"
                :class="recommendationBadge.className"
              >
                <i class="fas fa-badge-check mr-1" v-if="recommendationBadge.icon === 'check'"></i>
                <i class="fas fa-star mr-1" v-else-if="recommendationBadge.icon === 'star'"></i>
                <i class="fas fa-circle-xmark mr-1" v-else-if="recommendationBadge.icon === 'x'" style="font-size: 12px"></i>
                {{ recommendationBadge.text }}
              </span>
            </div>

            <!-- Bigger, more readable metrics -->
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div class="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div class="text-xs text-slate-500">正向</div>
                <div class="mt-1 flex items-baseline gap-2">
                  <div class="text-2xl font-bold text-slate-900">{{ emotionPct.positive }}%</div>
                </div>
              </div>

              <div class="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div class="text-xs text-slate-500">中性</div>
                <div class="mt-1 flex items-baseline gap-2">
                  <div class="text-2xl font-bold text-slate-900">{{ emotionPct.neutral }}%</div>
                </div>
              </div>

              <div class="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
                <div class="text-xs text-slate-500">负向</div>
                <div class="mt-1 flex items-baseline gap-2">
                  <div class="text-2xl font-bold text-slate-900">{{ emotionPct.negative }}%</div>
                </div>
              </div>
            </div>

            <div class="mt-3 text-xs text-slate-500">
              规则：正向≥80%显示“值得推荐”，正向≥95%显示“非常推荐”，负向≥50%显示“不值得”。
            </div>
          </div>

          <div class="card p-5 rounded-xl bg-white border border-slate-200 shadow-sm">
            <div class="flex justify-between items-center mb-4">
              <h4 class="text-lg font-semibold text-gray-800">高频关键词</h4>
              <div class="flex border border-slate-200 rounded-lg overflow-hidden bg-white">
                <button
                  class="px-3 py-1"
                  :class="wordcloudMode === 'pos' ? 'bg-primary text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
                  @click="$emit('toggle-wordcloud', 'pos')"
                >
                  正向
                </button>
                <button
                  class="px-3 py-1"
                  :class="wordcloudMode === 'neg' ? 'bg-primary text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
                  @click="$emit('toggle-wordcloud', 'neg')"
                >
                  负向
                </button>
              </div>
            </div>

            <div class="w-full h-64 bg-slate-50 rounded-lg border border-slate-200">
              <div v-if="wordcloudItems.length === 0" class="h-full w-full flex items-center justify-center text-gray-400">
                暂无词云数据
              </div>
              <div v-else ref="wordcloudEl" class="h-full w-full"></div>
            </div>
          </div>
        </div>

        <div class="card p-5 rounded-xl bg-white border border-slate-200 shadow-sm">
          <div class="flex justify-between items-center mb-4">
            <h4 class="text-lg font-semibold text-gray-800">高价值评论列表</h4>
            <div class="text-sm text-gray-500">按模型打分排序 · Top 10</div>
          </div>

          <div class="space-y-4">
            <div v-for="(c, idx) in highValueComments" :key="idx" class="border border-slate-200 rounded-xl p-4 bg-white">
              <div class="flex justify-between items-start mb-2">
                <div class="flex items-center">
                  <span
                    class="badge text-white mr-2"
                    :class="c.sentiment === '正向' ? 'bg-success' : c.sentiment === '负向' ? 'bg-danger' : 'bg-warning'"
                  >
                    {{ c.sentiment }}
                  </span>
                  <span class="text-sm text-gray-500">评分: {{ c.score.toFixed(1) }}</span>
                </div>
                <span class="text-xs text-gray-500">权重: {{ c.weight.toFixed(2) }}</span>
              </div>

              <p class="text-gray-700 mb-3 line-clamp-2">{{ c.text }}</p>

              <div class="flex justify-end">
                <button class="text-primary text-sm hover:text-primary/80 mr-3" @click="toggleExpand(idx)">
                  <i class="fas fa-expand-alt mr-1"></i> {{ expanded[idx] ? "收起" : "展开全文" }}
                </button>
                <button class="text-gray-500 text-sm hover:text-gray-700" @click="copyText(c.text)">
                  <i class="fas fa-copy mr-1"></i> 复制
                </button>
              </div>

              <div v-if="expanded[idx]" class="mt-3 text-gray-700">
                {{ c.text }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="p-4 border-t border-slate-200 flex justify-end gap-3 bg-white">
        <button class="btn btn-secondary px-4 py-2" @click="$emit('reanalyze')">
          <i class="fas fa-sync-alt mr-2"></i> 重新分析
        </button>
        <button class="btn btn-secondary px-4 py-2" @click="$emit('export')">
          <i class="fas fa-download mr-2"></i> 导出结果
        </button>
        <button class="btn btn-primary px-4 py-2" @click="$emit('close')">关闭</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import * as echarts from "echarts";
import "echarts-wordcloud";

type Spot = { id: string; name: string };

const props = defineProps<{
  visible: boolean;
  spot: Spot | null;
  sampleCount: number;
  analysisTime: string;
  modelVersion: string;
  loading: boolean;
  insufficient: boolean;
  emotionData: { name: string; value: number }[];

  // NEW: wordcloud data arrays from backend
  wordcloudPositive?: { word: string; weight: number }[];
  wordcloudNegative?: { word: string; weight: number }[];

  // keep for compatibility (no longer used)
  wordcloudUrl?: string;

  wordcloudMode: "pos" | "neg";
  highValueComments: { sentiment: "正向" | "中性" | "负向"; score: number; weight: number; text: string }[];
}>();

defineEmits<{
  (e: "close"): void;
  (e: "reanalyze"): void;
  (e: "export"): void;
  (e: "toggle-wordcloud", v: "pos" | "neg"): void;
  (e: "fetch-more"): void;
}>();

// ---- Emotion percent (avoid 499%) ----
const emotionPct = computed(() => {
  const total = Array.isArray(props.emotionData)
    ? props.emotionData.reduce((s: number, x: any) => s + Number(x?.value ?? 0), 0)
    : 0;
  const get = (name: string) =>
    Array.isArray(props.emotionData) ? Number(props.emotionData.find((x: any) => x?.name === name)?.value ?? 0) : 0;
  const pct = (v: number) => (total > 0 ? Math.round((v / total) * 100) : 0);
  return {
    positive: pct(get("正向")),
    neutral: pct(get("中性")),
    negative: pct(get("负向")),
  };
});

// ---- Recommendation badge ----
// Priority: negative >= 50% => 不值得
// Otherwise: positive >= 95% => 非常推荐
// Otherwise: positive >= 80% => 值得推荐
const recommendationBadge = computed(() => {
  const pos = Number(emotionPct.value.positive ?? 0);
  const neg = Number(emotionPct.value.negative ?? 0);

  if (neg >= 50) {
    return {
      text: "不值得",
      icon: "x" as const,
      className: "bg-rose-50 text-rose-700 ring-rose-200",
    };
  }

  if (pos >= 95) {
    return {
      text: "非常推荐",
      icon: "star" as const,
      className: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    };
  }

  if (pos >= 80) {
    return {
      text: "值得推荐",
      icon: "check" as const,
      className: "bg-sky-50 text-sky-700 ring-sky-200",
    };
  }

  return null;
});

// ---- Wordcloud render ----
const wordcloudEl = ref<HTMLDivElement | null>(null);
let wcChart: echarts.ECharts | null = null;

const wordcloudItems = computed(() => {
  const mode = props.wordcloudMode as "pos" | "neg";
  const src = mode === "neg" ? props.wordcloudNegative : props.wordcloudPositive;
  const arr = Array.isArray(src) ? src : [];
  return arr
    .filter((x: any) => x && x.word)
    .map((x: any) => ({ name: String(x.word), value: Number(x.weight ?? 1) }));
});

async function renderWordcloud() {
  await nextTick();
  if (!wordcloudEl.value) return;

  // dispose old chart
  if (wcChart) {
    wcChart.dispose();
    wcChart = null;
  }

  if (wordcloudItems.value.length === 0) return;

  try {
    wcChart = echarts.init(wordcloudEl.value);
    wcChart.setOption({
      tooltip: { show: true },
      series: [
        {
          type: "wordCloud",
          gridSize: 6,
          sizeRange: [12, 60],
          rotationRange: [0, 0],
          shape: "circle",
          textStyle: { fontFamily: "sans-serif" },
          data: wordcloudItems.value,
        },
      ],
    });
  } catch (e) {
    if (wcChart) {
      wcChart.dispose();
      wcChart = null;
    }
  }
}

watch(
  () => [props.visible, props.wordcloudMode, wordcloudItems.value.length],
  async () => {
    if (!props.visible) return;
    await renderWordcloud();
  }
);

onBeforeUnmount(() => {
  if (wcChart) {
    wcChart.dispose();
    wcChart = null;
  }
});

const expanded = reactive<Record<number, boolean>>({});

function toggleExpand(i: number) {
  expanded[i] = !expanded[i];
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // ignore
  }
}
</script>