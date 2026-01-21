<template>
  <div class="bg-white border-l border-gray-200 flex flex-col overflow-hidden">
    <div v-if="!spot" class="flex-1 flex flex-col items-center justify-center p-8 text-center">
      <div class="w-24 h-24 bg-gray-100 rounded-full flex items-center justify-center mb-4">
        <i class="fas fa-map-marker-alt text-4xl text-gray-400"></i>
      </div>
      <h3 class="text-xl font-semibold text-gray-700 mb-2">未选择景点</h3>
      <p class="text-gray-500 max-w-md">请从左侧列表中选择一个景点查看详细信息和评论分析</p>
    </div>

    <div v-else class="flex-1 flex flex-col">
      <div class="p-4 border-b border-gray-200">
        <div class="flex justify-between items-start">
          <div>
            <h2 class="text-xl font-bold text-gray-800">{{ spot.name }}</h2>
            <p class="text-gray-500 mt-1 flex items-center">
              <i class="fas fa-map-marker-alt mr-1"></i>
              {{ spot.province }}, {{ spot.city }}
            </p>
          </div>
          <div class="flex flex-col items-end">
            <span class="badge bg-primary/10 text-primary">热度: {{ formatHeat(spot.heat) }}</span>
          </div>
        </div>

        <div class="flex flex-wrap gap-3 mt-3">
          <span class="badge bg-success/10 text-success flex items-center">
            <i class="fas fa-star mr-1"></i> 评分: {{ spot.score.toFixed(1) }}
          </span>
          <span class="badge bg-info/10 text-info flex items-center">
            <i class="fas fa-comment mr-1"></i> 评论: {{ spot.commentCount.toLocaleString() }}
          </span>
        </div>
      </div>

      <ImageCarousel :images="images" @preview="$emit('preview-image', $event)" />

      <div class="p-4 border-b border-gray-200">
        <h3 class="text-lg font-semibold text-gray-800 mb-3">景点简介</h3>
        <p class="text-gray-600 mb-4">{{ spot.intro || "暂无简介（可后续接入 sights 表的简介字段）" }}</p>

        <div class="grid grid-cols-2 gap-3 text-sm">
          <div class="flex items-start">
            <i class="fas fa-map-marker-alt text-primary mt-1 mr-2"></i>
            <div>
              <span class="font-medium text-gray-700">地址</span>
              <p class="text-gray-500">{{ spot.info?.address || "-" }}</p>
            </div>
          </div>

          <div class="flex items-start">
            <i class="fas fa-clock text-primary mt-1 mr-2"></i>
            <div>
              <span class="font-medium text-gray-700">开放时间</span>
              <p class="text-gray-500">{{ spot.info?.openTime || "-" }}</p>
            </div>
          </div>

          <div class="flex items-start">
            <i class="fas fa-ticket-alt text-primary mt-1 mr-2"></i>
            <div>
              <span class="font-medium text-gray-700">门票</span>
              <p class="text-gray-500">{{ spot.info?.price || "-" }}</p>
            </div>
          </div>

          <div class="flex items-start">
            <i class="fas fa-subway text-primary mt-1 mr-2"></i>
            <div>
              <span class="font-medium text-gray-700">交通</span>
              <p class="text-gray-500">{{ spot.info?.traffic || "-" }}</p>
            </div>
          </div>
        </div>
      </div>

      <div v-if="isFetching" class="px-4 pt-3">
        <div class="text-sm font-medium text-gray-700 break-words">
          {{ progressText || "抓取中..." }}
        </div>
      </div>
      <CommentFetchBar
        :storedCount="storedCount"
        :targetCount="targetCount"
        :isFetching="isFetching"
        :progress="progress"
        @fetch="$emit('fetch-comments')"
      />

      <CommentList
        :comments="comments"
        :total="commentTotal"
        :page="commentPage"
        :pageSize="commentPageSize"
        :sort="commentSort"
        @update:page="$emit('update:commentPage', $event)"
        @update:pageSize="$emit('update:commentPageSize', $event)"
        @update:sort="$emit('update:commentSort', $event)"
        @preview-image="$emit('preview-image', $event)"
        @open-analysis="$emit('open-analysis')"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import ImageCarousel from "@/components/common/ImageCarousel.vue";
import CommentFetchBar from "@/components/common/CommentFetchBar.vue";
import CommentList from "@/components/common/CommentList.vue";

type Spot = {
  id: string;
  name: string;
  province: string;
  city: string;
  heat: number;
  score: number;
  commentCount: number;
  intro?: string;
  info?: { address?: string; openTime?: string; price?: string; traffic?: string };
};

type CommentItem = {
  id: string;
  userName: string;
  userScore: number;
  commentDate: string;
  addressIp?: string;
  content: string;
  imgUrls?: string[];
};

defineProps<{
  spot: Spot | null;
  images: string[];
  storedCount: number;
  targetCount: number;
  isFetching: boolean;
  progress: number;
  // Dynamic progress label text from parent (e.g. latest spider output line)
  progressText?: string;
  comments: CommentItem[];
  commentTotal: number;
  commentPage: number;
  commentPageSize: number;
  commentSort: string;
}>();

defineEmits<{
  (e: "fetch-comments"): void;
  (e: "update:commentPage", v: number): void;
  (e: "update:commentPageSize", v: number): void;
  (e: "update:commentSort", v: string): void;
  (e: "preview-image", url: string): void;
  (e: "open-analysis"): void;
}>();

function formatHeat(v: number) {
  const x = v <= 1 ? v * 100 : v;
  return x.toFixed(1);
}
</script>