<template>
  <div v-if="visible" class="modal-mask fixed inset-0 z-50 flex items-center justify-center">
    <div class="bg-black/90 p-4 w-full h-full flex items-center justify-center relative">
      <button class="absolute top-4 right-4 text-white text-2xl hover:text-gray-300" @click="$emit('close')">
        <i class="fas fa-times"></i>
      </button>
      <img :src="url" alt="图片预览" class="max-w-full max-h-full object-contain" />
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{ visible: boolean; url: string }>();
defineEmits<{ (e: "close"): void }>();
</script>