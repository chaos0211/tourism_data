<template>
  <div class="flex-1 overflow-y-auto p-4">
    <div class="flex justify-between items-center mb-4">
      <h3 class="text-lg font-semibold text-gray-800">用户评论</h3>
      <button class="btn btn-primary px-4 py-1.5 text-sm" @click="$emit('open-analysis')">
        <i class="fas fa-chart-pie mr-1"></i> 评论分析
      </button>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
      <div class="flex items-center">
        <span class="text-sm text-gray-500 mr-2">排序方式:</span>
        <select class="select text-sm py-1.5 w-auto" :value="sort" @change="$emit('update:sort', ($event.target as HTMLSelectElement).value)">
          <option value="time_desc">最新优先</option>
          <option value="time_asc">最早优先</option>
          <option value="score_desc">评分从高到低</option>
          <option value="score_asc">评分从低到高</option>
        </select>
      </div>

      <div class="flex items-center">
        <span class="text-sm text-gray-500 mr-2">每页显示:</span>
        <select class="select text-sm py-1.5 w-auto" :value="pageSize" @change="$emit('update:pageSize', Number(($event.target as HTMLSelectElement).value))">
          <option :value="10">10条</option>
          <option :value="20">20条</option>
          <option :value="50">50条</option>
        </select>
      </div>
    </div>

    <div class="space-y-4">
      <div v-for="c in comments" :key="c.id" class="card p-4">
        <div class="flex justify-between items-start">
          <div class="flex items-center">
            <div class="w-8 h-8 rounded-full bg-gray-200 flex items-center justify-center text-gray-600">
              <i class="fas fa-user"></i>
            </div>
            <div class="ml-3">
              <h4 class="font-medium text-gray-800">{{ c.userName }}</h4>
              <div class="flex items-center mt-0.5">
                <div class="flex text-warning">
                  <i v-for="n in 5" :key="n" :class="n <= Math.round(c.userScore) ? 'fas fa-star' : 'far fa-star'"></i>
                </div>
                <span class="text-xs text-gray-500 ml-2">{{ c.commentDate }}</span>
              </div>
            </div>
          </div>

          <span class="text-xs text-gray-500 bg-gray-100 px-2 py-0.5 rounded">
            IP: {{ c.addressIp || "未知" }}
          </span>
        </div>

        <div class="mt-3 text-gray-700">{{ c.content }}</div>

        <div v-if="c.imgUrls?.length" class="mt-3 flex gap-2">
          <img
            v-for="(img, idx) in c.imgUrls"
            :key="img + idx"
            :src="img"
            class="w-16 h-16 object-cover rounded cursor-pointer hover:opacity-90 transition-custom"
            @click="$emit('preview-image', img)"
          />
        </div>
      </div>
    </div>

    <div class="mt-6 flex justify-center">
      <Pagination
        :total="total"
        :page="page"
        :pageSize="pageSize"
        @update:page="$emit('update:page', $event)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import Pagination from "@/components/common/Pagination.vue";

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
  comments: CommentItem[];
  total: number;
  page: number;
  pageSize: number;
  sort: string;
}>();

defineEmits<{
  (e: "update:page", v: number): void;
  (e: "update:pageSize", v: number): void;
  (e: "update:sort", v: string): void;
  (e: "preview-image", url: string): void;
  (e: "open-analysis"): void;
}>();
</script>