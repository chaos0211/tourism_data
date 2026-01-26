<template>
  <div class="grid grid-cols-1 md:grid-cols-3 gap-6">
    <!-- 视图类型 -->
    <div>
      <div class="text-sm font-semibold text-gray-700 mb-2">视图类型</div>
      <div class="relative">
        <select class="sel" :value="chartType" @change="onChartTypeChange">
          <option value="bar">柱状图</option>
          <option value="scatter">散点图</option>
        </select>
      </div>
    </div>

    <!-- 数据分析类型 -->
    <div>
      <div class="text-sm font-semibold text-gray-700 mb-2">数据分析类型</div>
      <div class="relative">
        <select class="sel" :value="dim" @change="onDimChange">
          <option value="comment_count">评论总量</option>
          <option value="score">评分</option>
          <option value="good_rate">好评率</option>
          <option value="bad_rate">差评率</option>
          <option value="distance_km">距市中心距离</option>
          <option value="price">门票价格</option>
        </select>
      </div>
    </div>

    <!-- 城市（多选，最多 3 个） -->
    <div>
      <div class="text-sm font-semibold text-gray-700 mb-2">城市（最多选择 3 个）</div>

      <!-- 搜索输入框 + 重置（同一行） -->
      <div class="flex items-center gap-4">
        <div class="relative flex-1">
          <input
            class="sel"
            type="text"
            v-model="cityKeyword"
            :placeholder="selectedCityIds.length >= 3 ? '最多选择 3 个城市' : '输入城市关键字搜索'"
            :disabled="selectedCityIds.length >= 3"
            @focus="dropdownOpen = true"
            @keydown.down.prevent="moveActive(1)"
            @keydown.up.prevent="moveActive(-1)"
            @keydown.enter.prevent="selectActive()"
            @keydown.esc.prevent="dropdownOpen = false"
          />

          <!-- 候选下拉列表 -->
          <div
            v-if="dropdownOpen && filteredCities.length > 0 && selectedCityIds.length < 3"
            class="dropdown"
          >
            <button
              v-for="(c, idx) in filteredCities"
              :key="c.city_id"
              type="button"
              class="dropdown-item"
              :class="{ active: idx === activeIndex }"
              @click="addCity(c.city_id)"
            >
              <span class="truncate">{{ c.city_name }}</span>
              <span class="text-xs text-gray-500 ml-2">{{ c.city_id }}</span>
            </button>
          </div>

          <!-- 无结果提示 -->
          <div
            v-if="dropdownOpen && filteredCities.length === 0 && cityKeyword.trim() && selectedCityIds.length < 3"
            class="dropdown-empty"
          >
            暂无匹配城市
          </div>
        </div>

        <button type="button" class="btn-reset" @click="onReset">重置</button>
      </div>

      <!-- 已选城市标签 -->
      <div class="mt-3 flex flex-wrap gap-2">
        <span
          v-for="cid in selectedCityIds"
          :key="cid"
          class="tag"
          :title="getCityName(cid)"
        >
          <span class="truncate max-w-[120px]">{{ getCityName(cid) }}</span>
          <button class="tag-x" type="button" @click="removeCity(cid)">×</button>
        </span>
      </div>
    </div>

  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";

type CityItem = { city_id: string; city_name: string };

type ChartType = "bar" | "scatter";

type DimKey =
  | "comment_count"
  | "score"
  | "good_rate"
  | "bad_rate"
  | "distance_km"
  | "price";

const props = defineProps<{
  chartType: ChartType;
  dim: DimKey | string;
  cityIds: string[]; // 多选（最多 3 个）
  cityOptions: CityItem[];
}>();

const emit = defineEmits<{
  (e: "update:chartType", v: ChartType): void;
  (e: "update:dim", v: string): void;
  (e: "update:cityIds", v: string[]): void;
  (e: "reset"): void;
  (e: "cityKeywordChange", v: string): void;
}>();

const selectedCityIds = computed(() => props.cityIds ?? []);


const cityKeyword = ref<string>("");
const dropdownOpen = ref<boolean>(false);
const activeIndex = ref<number>(0);

// ✅ 选中城市的 id -> name 映射（避免 cityOptions 变化导致 tag 回退显示 id）
const cityNameMap = ref<Record<string, string>>({});

// 将外部 options 合并进本地映射（不会覆盖已存在的同 id 名称）
watch(
  () => props.cityOptions,
  (list) => {
    (list ?? []).forEach((c) => {
      if (c?.city_id && c?.city_name && !cityNameMap.value[c.city_id]) {
        cityNameMap.value[c.city_id] = c.city_name;
      }
    });
  },
  { immediate: true, deep: true }
);

const filteredCities = computed(() => {
  const kw = cityKeyword.value.trim();
  const list = props.cityOptions ?? [];

  // 过滤：已选城市 + 最多显示 20 条
  let base = list.filter((c) => !selectedCityIds.value.includes(c.city_id));

  if (!kw) {
    return base.slice(0, 20);
  }

  const lower = kw.toLowerCase();
  const res = base.filter((c) => {
    return (
      c.city_name.includes(kw) ||
      c.city_id.toLowerCase().includes(lower)
    );
  });

  return res.slice(0, 20);
});

watch(
  () => cityKeyword.value,
  (v) => {
    activeIndex.value = 0;
    dropdownOpen.value = true;
    // ✅ 输入即触发：通知父级去请求城市搜索 API
    emit("cityKeywordChange", (v ?? "").trim());
  }
);

function onChartTypeChange(ev: Event) {
  const v = (ev.target as HTMLSelectElement).value as ChartType;
  emit("update:chartType", v);
}

function onDimChange(ev: Event) {
  const v = (ev.target as HTMLSelectElement).value;
  emit("update:dim", v);
}

function isSelected(cityId: string) {
  return selectedCityIds.value.includes(cityId);
}

function addCity(cityId: string) {
  if (!cityId) return;
  if (selectedCityIds.value.length >= 3) return;
  if (isSelected(cityId)) return;

  // ✅ 记住名称，保证 tag 永远显示 city_name
  const found =
    filteredCities.value.find((x) => x.city_id === cityId) ||
    (props.cityOptions ?? []).find((x) => x.city_id === cityId);
  if (found?.city_name) {
    cityNameMap.value[cityId] = found.city_name;
  }

  emit("update:cityIds", [...selectedCityIds.value, cityId]);
  cityKeyword.value = "";
  dropdownOpen.value = false;
  activeIndex.value = 0;
}

function moveActive(delta: number) {
  if (!dropdownOpen.value) dropdownOpen.value = true;
  const n = filteredCities.value.length;
  if (n <= 0) return;
  const next = activeIndex.value + delta;
  activeIndex.value = (next % n + n) % n;
}

function selectActive() {
  if (!dropdownOpen.value) return;
  const c = filteredCities.value[activeIndex.value];
  if (!c) return;
  addCity(c.city_id);
}

function removeCity(cityId: string) {
  emit(
    "update:cityIds",
    selectedCityIds.value.filter((x) => x !== cityId)
  );
  // 可选：移除映射，避免无限增长
  if (cityNameMap.value[cityId]) {
    delete cityNameMap.value[cityId];
  }
}

function getCityName(cityId: string) {
  return (
    cityNameMap.value[cityId] ||
    props.cityOptions.find((x) => x.city_id === cityId)?.city_name ||
    cityId
  );
}

function onReset() {
  emit("update:chartType", "bar");
  emit("update:dim", "comment_count");
  emit("update:cityIds", []);
  emit("reset");
  cityKeyword.value = "";
  emit("cityKeywordChange", "");
  dropdownOpen.value = false;
  activeIndex.value = 0;
}
</script>

<style scoped>
/* ✅ tt.html 原样风格：大输入框、圆角、浅边框 */
.sel {
  width: 100%;
  height: 48px;
  padding: 0 14px;
  border-radius: 12px;
  border: 1px solid rgb(229, 231, 235);
  outline: none;
  background: #fff;
  color: #111827;
  font-size: 14px;
}
.sel:focus {
  border-color: rgb(59, 130, 246);
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.tag {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  padding: 6px 10px;
  border-radius: 9999px;
  border: 1px solid rgb(229, 231, 235);
  background: #f9fafb;
  color: #111827;
  font-size: 13px;
}

.tag-x {
  width: 18px;
  height: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 9999px;
  border: 1px solid rgb(229, 231, 235);
  background: #fff;
  color: #6b7280;
  line-height: 1;
}
.tag-x:hover {
  color: #111827;
  border-color: rgb(209, 213, 219);
}

.btn-reset {
  height: 48px;
  padding: 0 18px;
  border-radius: 12px;
  border: 1px solid rgb(37, 99, 235);
  background: rgb(37, 99, 235);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}
.btn-reset:hover {
  border-color: rgb(29, 78, 216);
  background: rgb(29, 78, 216);
}
.btn-reset:active {
  background: rgb(30, 64, 175);
  border-color: rgb(30, 64, 175);
}

.dropdown {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  right: 0;
  z-index: 20;
  max-height: 240px;
  overflow: auto;
  border-radius: 12px;
  border: 1px solid rgb(229, 231, 235);
  background: #fff;
  box-shadow: 0 10px 24px rgba(17, 24, 39, 0.12);
}

.dropdown-item {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  text-align: left;
  font-size: 14px;
  color: #111827;
}

.dropdown-item:hover {
  background: #f9fafb;
}

.dropdown-item.active {
  background: rgba(59, 130, 246, 0.08);
}

.dropdown-empty {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  right: 0;
  z-index: 20;
  padding: 10px 12px;
  border-radius: 12px;
  border: 1px solid rgb(229, 231, 235);
  background: #fff;
  color: #6b7280;
  font-size: 13px;
}
</style>