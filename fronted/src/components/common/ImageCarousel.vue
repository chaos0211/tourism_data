<template>
  <div class="relative h-64 bg-gray-100">
    <div class="h-full flex overflow-hidden">
      <div
        v-for="(img, idx) in safeImages"
        :key="img + idx"
        class="carousel-item min-w-full h-full"
        :style="{ transform: `translateX(-${current * 100}%)` }"
      >
        <img
          :src="img"
          class="w-full h-full object-cover cursor-pointer"
          @click="$emit('preview', img)"
        />
      </div>
    </div>

    <button
      class="absolute left-2 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-black/30 text-white flex items-center justify-center hover:bg-black/50 transition-custom"
      @click="prev"
    >
      <i class="fas fa-chevron-left"></i>
    </button>

    <button
      class="absolute right-2 top-1/2 -translate-y-1/2 w-10 h-10 rounded-full bg-black/30 text-white flex items-center justify-center hover:bg-black/50 transition-custom"
      @click="next"
    >
      <i class="fas fa-chevron-right"></i>
    </button>

    <div class="absolute bottom-3 left-1/2 -translate-x-1/2 flex space-x-2">
      <button
        v-for="(_, idx) in safeImages"
        :key="'dot-' + idx"
        class="w-2.5 h-2.5 rounded-full hover:bg-white transition-custom"
        :class="idx === current ? 'bg-white' : 'bg-white/50'"
        @click="current = idx"
      ></button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";

const props = defineProps<{ images: string[] }>();
defineEmits<{ (e: "preview", url: string): void }>();

const safeImages = computed(() =>
  props.images?.length ? props.images : ["https://design.gemcoder.com/staticResource/echoAiSystemImages/6c674305ea10f62aae90da764c86a307.png"]
);

const current = ref(0);
let timer: number | null = null;

function next() {
  current.value = (current.value + 1) % safeImages.value.length;
}
function prev() {
  current.value = (current.value - 1 + safeImages.value.length) % safeImages.value.length;
}

function start() {
  stop();
  timer = window.setInterval(next, 5000);
}
function stop() {
  if (timer) window.clearInterval(timer);
  timer = null;
}

watch(
  () => safeImages.value.length,
  () => {
    current.value = 0;
    start();
  }
);

onMounted(start);
onUnmounted(stop);
</script>