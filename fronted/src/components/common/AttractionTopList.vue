<template>
  <div class="space-y-2">
    <div class="flex items-center justify-between text-xs text-slate-500">
      <span>{{ title || '城市Top景点' }}</span>
      <span v-if="city" class="text-slate-700">{{ city }}</span>
    </div>

    <ul class="divide-y divide-slate-100 rounded-xl border border-slate-100 bg-white">
      <li
        v-for="(it, idx) in items"
        :key="idx"
        class="flex items-center justify-between px-4 py-3"
      >
        <div class="min-w-0">
          <div class="truncate text-sm font-medium text-slate-900">{{ it.name }}</div>
          <div class="mt-1 text-xs text-slate-500">
            heat: {{ it.heat }} · comments: {{ it.comments }}
          </div>
        </div>
        <div class="ml-4 text-xs text-slate-600">{{ it.score }}</div>
      </li>

      <li v-if="!items.length" class="px-4 py-6 text-center text-sm text-slate-500">
        暂无数据
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
type TopItem = { name: string; heat: number | string; comments: number | string; score: number | string }

defineProps<{
  title?: string
  city?: string
  items: TopItem[]
}>()
</script>