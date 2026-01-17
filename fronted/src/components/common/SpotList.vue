<template>
  <div class="overflow-y-auto bg-gray-50 p-4">
    <div class="mb-4">
      <h2 class="text-lg font-semibold text-gray-800 flex items-center">
        <i class="fas fa-th-list text-primary mr-2"></i>
        Top10 热门景点
      </h2>
    </div>

    <div v-if="keywordTrim && searchResults.length" class="mb-6">
      <div class="flex items-center mb-3">
        <span class="text-sm font-medium text-primary bg-primary/10 px-3 py-1 rounded-full">
          <i class="fas fa-search mr-1"></i> 搜索结果
        </span>
      </div>
      <div class="grid grid-cols-1 gap-4">
        <SpotCard
          v-for="s in searchResults"
          :key="'sr-' + s.id"
          :spot="s"
          :active="s.id === activeSpotId"
          @select="$emit('select', s)"
        />
      </div>
    </div>

    <div class="grid grid-cols-1 gap-4">
      <SpotCard
        v-for="s in hotList"
        :key="'hot-' + s.id"
        :spot="s"
        :active="s.id === activeSpotId"
        @select="$emit('select', s)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import SpotCard from "@/components/common/SpotCard.vue";

type Spot = {
  id: string;
  name: string;
  province: string;
  city: string;
  heat: number;
  score: number;
  commentCount: number;
  coverUrl?: string;
};

const props = defineProps<{
  keyword: string;
  searchResults: Spot[];
  hotList: Spot[];
  activeSpotId: string | null;
}>();

defineEmits<{
  (e: "select", spot: Spot): void;
}>();

const keywordTrim = computed(() => props.keyword.trim());
</script>