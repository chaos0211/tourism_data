<!-- frontend/src/components/common/MetricCard.vue -->
<template>
  <div class="bg-white rounded-xl shadow p-4 flex items-center gap-3">
    <div class="w-10 h-10 rounded-lg bg-slate-100 flex items-center justify-center">
      <i :class="icon" class="text-slate-600"></i>
    </div>
    <div class="flex-1">
      <div class="text-xs text-slate-500">{{ title }}</div>
      <div class="text-xl font-bold">
        {{ value }}<span v-if="suffix" class="text-sm font-medium text-slate-500 ml-1">{{ suffix }}</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  title: string;
  value: string | number;
  suffix?: string;
  icon?: string;
}>();
</script>