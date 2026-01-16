<!-- frontend/src/components/common/SectionHeader.vue -->
<template>
  <div class="flex items-start justify-between gap-4">
    <div>
      <h2 class="text-xl font-bold">{{ title }}</h2>
      <p v-if="desc" class="text-sm text-slate-500 mt-1">{{ desc }}</p>
    </div>
    <slot name="right" />
  </div>
</template>

<script setup lang="ts">
defineProps<{ title: string; desc?: string }>();
</script>