<template>
  <nav class="flex items-center justify-between gap-3 flex-wrap">
    <!-- Left: First / Prev / Page numbers / Next / Last -->
    <div class="flex items-center space-x-1">
      <button
        class="px-3 py-1 rounded border border-gray-300 text-gray-500 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="page <= 1"
        @click="goFirst"
      >
        首页
      </button>

      <button
        class="px-3 py-1 rounded border border-gray-300 text-gray-500 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="page <= 1"
        @click="$emit('update:page', page - 1)"
      >
        <i class="fas fa-chevron-left text-sm"></i>
      </button>

      <button
        v-for="p in pagesToShow"
        :key="'p-' + p"
        class="px-3 py-1 rounded border"
        :class="p === page ? 'border-primary bg-primary text-white' : 'border-gray-300 text-gray-700 hover:bg-gray-50'"
        @click="$emit('update:page', p)"
      >
        {{ p }}
      </button>

      <button
        class="px-3 py-1 rounded border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="page >= totalPages"
        @click="$emit('update:page', page + 1)"
      >
        <i class="fas fa-chevron-right text-sm"></i>
      </button>

      <button
        class="px-3 py-1 rounded border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="page >= totalPages"
        @click="goLast"
      >
        末页
      </button>

      <span class="ml-2 text-sm text-gray-500">共 {{ totalPages }} 页</span>
    </div>

    <!-- Right: Jump -->
    <div class="flex items-center space-x-2">
      <span class="text-sm text-gray-500">跳转到</span>
      <input
        v-model="jumpInput"
        type="number"
        inputmode="numeric"
        min="1"
        :max="totalPages"
        class="w-20 px-2 py-1 rounded border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary"
        @keydown.enter.prevent="jump"
      />
      <span class="text-sm text-gray-500">页</span>
      <button
        class="px-3 py-1 rounded border border-gray-300 text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
        :disabled="!canJump"
        @click="jump"
      >
        跳转
      </button>
    </div>
  </nav>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";

const props = defineProps<{ total: number; page: number; pageSize: number }>();
const emit = defineEmits<{ (e: "update:page", v: number): void }>();

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)));

const pagesToShow = computed(() => {
  const max = totalPages.value;
  const cur = props.page;
  const out: number[] = [];
  const start = Math.max(1, cur - 2);
  const end = Math.min(max, cur + 2);
  for (let i = start; i <= end; i++) out.push(i);
  return out;
});

// Jump input
const jumpInput = ref<string>(String(props.page));

watch(
  () => props.page,
  (p) => {
    // keep input in sync when user clicks pagination
    jumpInput.value = String(p);
  }
);

const canJump = computed(() => {
  const n = Number(jumpInput.value);
  return Number.isFinite(n) && n >= 1 && n <= totalPages.value && n !== props.page;
});

function clampPage(n: number) {
  if (!Number.isFinite(n)) return props.page;
  return Math.min(totalPages.value, Math.max(1, Math.floor(n)));
}

function goFirst() {
  if (props.page <= 1) return;
  emit("update:page", 1);
}

function goLast() {
  if (props.page >= totalPages.value) return;
  emit("update:page", totalPages.value);
}

function jump() {
  const target = clampPage(Number(jumpInput.value));
  if (target === props.page) return;
  emit("update:page", target);
}
</script>