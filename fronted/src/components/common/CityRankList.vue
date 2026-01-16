<!-- frontend/src/components/common/CityRankList.vue -->
<template>
  <div class="space-y-2">
    <button
      v-for="(it, idx) in items"
      :key="it.name"
      class="w-full flex items-center gap-3 p-3 rounded-lg hover:bg-slate-50 transition text-left"
      @click="$emit('select', it.name)"
    >
      <div class="w-8 h-8 rounded-full bg-slate-100 flex items-center justify-center text-slate-600 font-bold text-sm">
        {{ idx + 1 }}
      </div>
      <div class="flex-1 min-w-0">
        <div class="font-semibold truncate">{{ it.name }}</div>
        <div class="text-xs text-slate-500">热度指数: {{ it.heat }}</div>
      </div>
      <div class="text-sm font-bold flex items-center gap-1">
        <i class="fas fa-fire-alt text-orange-500"></i>
        {{ it.heat }}
      </div>
    </button>
  </div>
</template>

<script setup lang="ts">
defineProps<{ items: Array<{ name: string; heat: number; img?: string }> }>();
defineEmits<{ (e: "select", cityName: string): void }>();
</script>