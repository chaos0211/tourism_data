<template>
  <div
    class="card spot-card cursor-pointer"
    :class="active ? 'ring-2 ring-primary/40' : ''"
    @click="$emit('select', spot)"
  >
    <div class="flex flex-col sm:flex-row">
      <div class="w-full sm:w-1/3 h-40 sm:h-auto relative overflow-hidden rounded-l-lg sm:rounded-r-none">
        <img
          :src="spot.coverUrl || fallback"
          :alt="spot.name"
          class="w-full h-full object-cover transition-transform duration-500 hover:scale-105"
        />
      </div>

      <div class="w-full sm:w-2/3 p-4 flex flex-col">
        <div class="flex justify-between items-start">
          <h3 class="text-lg font-semibold text-gray-800 hover:text-primary transition-custom">
            {{ spot.name }}
          </h3>
          <span class="badge bg-primary/10 text-primary">
            热度: {{ formatHeat(spot.heat) }}
          </span>
        </div>

        <p class="text-gray-500 text-sm mt-1 flex items-center">
          <i class="fas fa-map-marker-alt mr-1"></i>
          {{ spot.province }}, {{ spot.city }}
        </p>

        <div class="flex flex-wrap gap-2 mt-3">
          <span class="badge bg-success/10 text-success flex items-center">
            <i class="fas fa-star mr-1"></i> 评分: {{ spot.score.toFixed(1) }}
          </span>
          <span class="badge bg-info/10 text-info flex items-center">
            <i class="fas fa-comment mr-1"></i> 评论: {{ formatInt(spot.commentCount) }}
          </span>
        </div>

        <div class="mt-auto pt-4 flex justify-end">
          <button class="btn btn-primary px-4 py-1.5 text-sm" @click.stop="$emit('select', spot)">
            查看详情 <i class="fas fa-arrow-right ml-1"></i>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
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

defineProps<{
  spot: Spot;
  active: boolean;
}>();

defineEmits<{
  (e: "select", spot: Spot): void;
}>();

const fallback =
  "https://design.gemcoder.com/staticResource/echoAiSystemImages/6087ee9643d9fcc6edd0f9af38a55df4.png";

function formatInt(v: number) {
  return v.toLocaleString();
}

function formatHeat(v: number) {
  // 如果后端未来给 0-1，就自动转 0-100
  const x = v <= 1 ? v * 100 : v;
  return x.toFixed(1);
}
</script>