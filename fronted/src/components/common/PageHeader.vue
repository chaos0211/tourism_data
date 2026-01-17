<template>
  <header class="bg-white shadow-sm z-10">
    <div class="container mx-auto px-4 py-4">
      <h1 class="text-[clamp(1.5rem,3vw,2rem)] font-bold text-gray-800">
        {{ title }}
      </h1>
      <p class="text-gray-500 mt-1">{{ subtitle }}</p>
    </div>
  </header>
</template>

<script setup lang="ts">
defineProps<{
  title: string;
  subtitle: string;
}>();
</script>