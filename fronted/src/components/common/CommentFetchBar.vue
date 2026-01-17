<template>
  <div class="p-4 border-b border-gray-200 bg-gray-50">
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div>
        <h3 class="text-lg font-semibold text-gray-800">评论数据管理</h3>
        <p class="text-sm text-gray-500 mt-1">
          已入库评论：
          <span class="font-medium text-primary">{{ storedCount.toLocaleString() }}</span>
          /目标：
          <span class="font-medium"> 3000 </span>
        </p>
      </div>

      <button class="btn btn-primary px-6 py-2" :disabled="isFetching" @click="$emit('fetch')">
        <i class="fas fa-download mr-2"></i>
        {{ isFetching ? "抓取中..." : "获取评论信息" }}
      </button>
    </div>

    <div v-if="isFetching" class="mt-4">
      <div class="flex justify-between text-sm mb-1">
        <span>抓取中...</span>
        <span>{{ progress }}%</span>
      </div>
      <div class="w-full bg-gray-200 rounded-full h-2">
        <div class="bg-primary h-2 rounded-full" :style="{ width: `${progress}%` }"></div>
      </div>
      <p class="text-xs text-gray-500 mt-1">进度仅示例：后续请接入后端任务进度。</p>
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  storedCount: number;
  targetCount: number;
  isFetching: boolean;
  progress: number;
}>();

defineEmits<{ (e: "fetch"): void }>();
</script>