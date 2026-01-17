<template>
  <div class="bg-white border-b border-gray-200 py-4 z-10">
    <div class="container mx-auto px-4">
      <div class="flex flex-wrap gap-4 items-center">
        <div class="w-full sm:w-auto sm:flex-1">
          <label class="block text-sm font-medium text-gray-700 mb-1">省份</label>
          <select class="select" :value="province" @change="$emit('update:province', ($event.target as HTMLSelectElement).value)">
            <option v-for="p in provinces" :key="p.value" :value="p.value">{{ p.label }}</option>
          </select>
        </div>

        <div class="w-full sm:w-auto sm:flex-1">
          <label class="block text-sm font-medium text-gray-700 mb-1">城市</label>
          <select
            class="select"
            :disabled="!province"
            :value="city"
            @change="$emit('update:city', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="c in cities" :key="c.value" :value="c.value">{{ c.label }}</option>
          </select>
        </div>

        <div class="w-full sm:w-auto sm:flex-2">
          <label class="block text-sm font-medium text-gray-700 mb-1">景点名称</label>
          <input
            class="input"
            placeholder="可输入景点名关键词"
            :value="keyword"
            @input="$emit('update:keyword', ($event.target as HTMLInputElement).value)"
          />
        </div>

        <div class="w-full sm:w-auto sm:flex-1">
          <label class="block text-sm font-medium text-gray-700 mb-1">排序方式</label>
          <select class="select" :value="sortBy" @change="$emit('update:sortBy', ($event.target as HTMLSelectElement).value)">
            <option value="heat_score_desc">热度评分 降序</option>
            <option value="score_desc">评分 降序</option>
            <option value="comment_count_desc">评论数 降序</option>
            <option value="score_asc">评分 升序</option>
            <option value="comment_count_asc">评论数 升序</option>
          </select>
        </div>

        <div class="w-full sm:w-auto flex gap-2 pt-6 sm:pt-6">
          <button class="btn btn-primary px-4 py-2" @click="$emit('search')">
            <i class="fas fa-search mr-2"></i> 查询
          </button>
          <button class="btn btn-secondary px-4 py-2" @click="$emit('reset')">
            <i class="fas fa-sync-alt mr-2"></i> 重置
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
type Option = { label: string; value: string };

defineProps<{
  provinces: Option[];
  cities: Option[];
  province: string;
  city: string;
  keyword: string;
  sortBy: string;
}>();

defineEmits<{
  (e: "update:province", v: string): void;
  (e: "update:city", v: string): void;
  (e: "update:keyword", v: string): void;
  (e: "update:sortBy", v: string): void;
  (e: "search"): void;
  (e: "reset"): void;
}>();
</script>