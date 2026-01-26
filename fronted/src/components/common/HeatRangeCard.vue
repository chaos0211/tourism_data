<template>
  <div class="absolute right-6 top-14 w-[240px] bg-white rounded-xl shadow-md border border-gray-200 p-4">
    <div class="flex items-center justify-between mb-2">
      <div class="text-sm font-semibold text-gray-800">景点热度</div>
      <div class="text-xs text-gray-400">{{ displayValue }}</div>
    </div>

    <!-- 0 / 5 / 10 标记 -->
<!--    <div class="flex justify-between text-xs text-gray-400 px-1 mb-2">-->
<!--      <span>0</span>-->
<!--      <span>5</span>-->
<!--      <span>10</span>-->
<!--    </div>-->

    <!-- 双端 range（min + max） -->
    <div class="relative w-full h-6 select-none">
      <!-- 背景轨道 -->
      <div
        class="absolute left-0 right-0 top-1/2 -translate-y-1/2 h-1.5 rounded-full bg-gray-200"
      ></div>

      <!-- 选中区间轨道 -->
      <div
        class="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full bg-blue-600"
        :style="selectedTrackStyle"
      ></div>

      <!-- min slider -->
      <input
        class="range-thumb range-min"
        type="range"
        min="0"
        max="10"
        step="1"
        :value="minValue"
        @input="onMinInput"
      />

      <!-- max slider -->
      <input
        class="range-thumb range-max"
        type="range"
        min="0"
        max="10"
        step="1"
        :value="maxValue"
        @input="onMaxInput"
      />
    </div>

  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  min: number;
  max: number;
}>();

const emit = defineEmits<{
  (e: "update:min", v: number): void;
  (e: "update:max", v: number): void;
}>();

const clamp = (v: number) => {
  if (Number.isNaN(v)) return 0;
  return Math.min(10, Math.max(0, v));
};

const minValue = computed(() => clamp(props.min ?? 0));
const maxValue = computed(() => clamp(props.max ?? 10));

function onMinInput(ev: Event) {
  let v = Number((ev.target as HTMLInputElement).value);
  v = clamp(v);
  // 保证 min <= max
  if (v > maxValue.value) v = maxValue.value;
  emit("update:min", v);
}

function onMaxInput(ev: Event) {
  let v = Number((ev.target as HTMLInputElement).value);
  v = clamp(v);
  // 保证 max >= min
  if (v < minValue.value) v = minValue.value;
  emit("update:max", v);
}

const displayValue = computed(() => {
  const a = String(minValue.value).padStart(2, "0");
  const b = String(maxValue.value).padStart(2, "0");
  return `${a}~${b}`;
});

const selectedTrackStyle = computed(() => {
  const left = (minValue.value / 10) * 100;
  const right = (maxValue.value / 10) * 100;
  return {
    left: `${left}%`,
    width: `${Math.max(0, right - left)}%`,
  };
});
</script>

<style scoped>
/* 复刻 tt.html 的蓝色轨道/圆形滑块，并实现双端拖动 */
.range-thumb {
  position: absolute;
  left: 0;
  top: 0;
  width: 100%;
  height: 24px;
  background: transparent;
  margin: 0;
  pointer-events: none; /* 只允许滑块本身响应 */
  -webkit-appearance: none;
  appearance: none;
}

.range-thumb::-webkit-slider-runnable-track {
  height: 24px;
  background: transparent;
}

.range-thumb::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 18px;
  height: 18px;
  border-radius: 999px;
  background: #2563eb;
  border: 2px solid #ffffff;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.18);
  pointer-events: auto; /* 让滑块可拖动 */
}

/* Firefox */
.range-thumb::-moz-range-track {
  height: 24px;
  background: transparent;
}

.range-thumb::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 999px;
  background: #2563eb;
  border: 2px solid #ffffff;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.18);
  pointer-events: auto;
}

/* 保证 max 的滑块优先级更高，避免重叠时拖不动 */
.range-max {
  z-index: 20;
}

.range-min {
  z-index: 10;
}
</style>