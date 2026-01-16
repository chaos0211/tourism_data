<template>
  <div class="flex items-start justify-between">
    <div class="min-w-0">
      <div class="text-xs text-slate-500">已选城市</div>
      <div class="mt-1 truncate text-xl font-semibold text-slate-900">
        {{ city || '—' }}
      </div>
      <div v-if="subtitle" class="mt-1 text-xs text-slate-500">{{ subtitle }}</div>
    </div>

    <div class="rounded-full bg-white px-3 py-1 text-xs text-slate-600 shadow-sm">
      {{ badge || '点击地图城市查看' }}
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  city?: string
  subtitle?: string
  badge?: string
}>()
</script>