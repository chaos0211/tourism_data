<template>
  <div class="p-6 h-full flex flex-col">
    <!-- Header / Filters -->
    <div class="bg-white p-4 rounded-lg shadow-sm mb-4">
      <div class="flex flex-wrap items-center gap-4">
        <h2 class="text-lg font-semibold text-gray-800 mr-4">爬虫管理</h2>
        
        <!-- Province Select -->
        <div class="flex items-center">
          <label class="mr-2 text-sm text-gray-600">省份</label>
          <select 
            v-model="selectedProvince" 
            @change="onProvinceChange"
            class="border border-gray-300 rounded px-2 py-1 text-sm focus:outline-none focus:border-primary"
          >
            <option value="">全部</option>
            <option v-for="p in provinceOptions" :key="p.value" :value="p.value">
              {{ p.label }}
            </option>
          </select>
        </div>

        <!-- City Select -->
        <div class="flex items-center">
          <label class="mr-2 text-sm text-gray-600">城市</label>
          <select 
            v-model="selectedCity"
            @change="handleSearch"
            class="border border-gray-300 rounded px-2 py-1 text-sm focus:outline-none focus:border-primary"
          >
            <option value="">全部</option>
            <option v-for="c in cityOptions" :key="c.value" :value="c.value">
              {{ c.label }}
            </option>
          </select>
        </div>

        <!-- Actions -->
        <div class="ml-auto flex items-center gap-3">
          <button
            @click="handleSearch"
            class="bg-blue-50 text-blue-600 px-4 py-1.5 rounded-lg text-sm font-medium hover:bg-blue-100 transition-colors flex items-center"
          >
            <i class="fas fa-search mr-2"></i> 搜索
          </button>

          <button
            @click="handleRunSpider"
            :disabled="spiderRunning || !selectedCity"
            class="bg-primary text-white px-4 py-1.5 rounded-lg text-sm font-medium hover:bg-primary-dark transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center"
          >
            <i :class="spiderRunning ? 'fas fa-spinner fa-spin' : 'fas fa-bug'" class="mr-2"></i>
            {{ spiderRunning ? '爬取中...' : '开始爬取' }}
          </button>
        </div>
      </div>

      <!-- Progress Bar (Simulated or Real) -->
      <div v-if="spiderMessage" class="mt-4 p-3 bg-gray-50 rounded border border-gray-200 text-sm flex items-center justify-between">
        <span class="text-gray-700">
            <i class="fas fa-info-circle text-info mr-2"></i>
            {{ spiderMessage }}
        </span>
        <span v-if="spiderRunning" class="text-xs text-gray-500">正在后台执行...</span>
      </div>
    </div>

    <!-- Data Table Container -->
    <div class="bg-white rounded-lg shadow-sm flex-1 flex flex-col overflow-hidden relative">
      <!-- Table Scroll Area -->
      <div class="flex-1 overflow-auto relative w-full">
        <table class="w-full text-left border-collapse min-w-[1500px]">
          <thead class="bg-gray-50 sticky top-0 z-10">
            <tr>
              <th v-for="col in columns" :key="col.key" class="px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wider border-b">
                {{ col.label }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-if="loading" class="animate-pulse">
                <td :colspan="columns.length" class="p-4 text-center text-gray-500">加载中...</td>
            </tr>
            <tr v-else-if="items.length === 0">
                <td :colspan="columns.length" class="p-8 text-center text-gray-400">暂无数据</td>
            </tr>
            <tr v-for="item in items" :key="item.id" class="hover:bg-gray-50 transition-colors text-sm">
              <td class="px-4 py-2 border-b">{{ item.id }}</td>
              <td class="px-4 py-2 border-b font-medium text-gray-900">{{ item.city_name }}</td>
              <td class="px-4 py-2 border-b">{{ item.province }}</td>
              <td class="px-4 py-2 border-b">{{ item.ctrip_id }}</td>
              <td class="px-4 py-2 border-b min-w-[200px]">{{ item.name }}</td>
              <td class="px-4 py-2 border-b text-orange-500 font-bold">{{ item.score }}</td>
              <td class="px-4 py-2 border-b">{{ item.heat_score }}</td>
              <td class="px-4 py-2 border-b">{{ item.price }}</td>
              <td class="px-4 py-2 border-b truncate max-w-[200px]" :title="item.address">{{ item.address }}</td>
              <td class="px-4 py-2 border-b">{{ item.ranking_text }}</td>
              <td class="px-4 py-2 border-b">{{ item.comment_count_all }}</td>
              <td class="px-4 py-2 border-b text-green-600">{{ item.comment_count_good }}</td>
              <td class="px-4 py-2 border-b text-red-500">{{ item.comment_count_bad }}</td>
              <td class="px-4 py-2 border-b truncate max-w-[150px]">{{ item.location }}</td>
              <td class="px-4 py-2 border-b text-xs text-gray-400">{{ item.updated_at }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Pagination Footer -->
      <div class="border-t border-gray-100 p-3 bg-white flex items-center justify-between">
         <div class="flex items-center text-sm text-gray-600">
            <span>每页显示</span>
            <select v-model="pageSize" @change="handleSearch" class="mx-2 border rounded px-1 py-0.5">
                <option :value="10">10</option>
                <option :value="20">20</option>
                <option :value="50">50</option>
                <option :value="100">100</option>
            </select>
            <span>条，共 {{ total }} 条</span>
         </div>

         <Pagination
           :current="currentPage"
           :total="total"
           :pageSize="pageSize"
           @change="onPageChange"
         />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue';
import spider, { type CtripSightDTO, type CityFilterItemOut } from '@/api/spider';
import Pagination from '@/components/common/Pagination.vue';

type SelectOption = { label: string; value: string };
type CitySelectOption = SelectOption & { city_id: string; city_name: string; province?: string | null };

const fetchProvinces = () => (spider as any).fetchProvinces?.() ?? (spider as any).fetchSpiderProvinces?.();

// cities API: some versions expect (province?: string), others expect ({ province?: string })
const fetchCities = (province?: string) => {
  const fnA = (spider as any).fetchCities;
  const fnB = (spider as any).fetchSpiderCities;
  // Prefer calling with string province first
  if (typeof fnA === 'function') return fnA(province);
  if (typeof fnB === 'function') return fnB(province);
  return Promise.resolve([]);
};

function normalizeOptions(raw: any): SelectOption[] {
  if (!raw) return [];
  // backend may return string[] like ["浙江","四川"]
  if (Array.isArray(raw) && raw.length > 0 && typeof raw[0] === 'string') {
    return (raw as string[]).map((s) => ({ label: s, value: s }));
  }
  // already SelectOption[]
  return raw as SelectOption[];
}

// State
const provinceOptions = ref<SelectOption[]>([]);
const cityOptions = ref<CitySelectOption[]>([]);
const cityRawList = ref<CityFilterItemOut[]>([]);
const selectedProvince = ref('');
const selectedCity = ref(''); // This holds city_id usually, but spider needs city_name

const items = ref<CtripSightDTO[]>([]);
const total = ref(0);
const currentPage = ref(1);
const pageSize = ref(20);
const loading = ref(false);

const spiderRunning = ref(false);
const spiderMessage = ref('');

const columns = [
    { key: 'id', label: 'ID' },
    { key: 'city_name', label: '城市' },
    { key: 'province', label: '省份' },
    { key: 'ctrip_id', label: '携程ID' },
    { key: 'name', label: '景点名称' },
    { key: 'score', label: '评分' },
    { key: 'heat_score', label: '热度分' },
    { key: 'price', label: '价格' },
    { key: 'address', label: '地址' },
    { key: 'ranking_text', label: '榜单' },
    { key: 'comment_all', label: '总评' },
    { key: 'comment_good', label: '好评' },
    { key: 'comment_bad', label: '差评' },
    { key: 'location', label: '区域' },
    { key: 'updated_at', label: '更新时间' },
];

// Lifecycle
onMounted(async () => {
    await loadProvinces();
    await loadCities();
    await handleSearch();
});

// Methods
async function loadProvinces() {
  try {
    // Use spider module endpoints: /api/analytics/options/provinces
    const raw = await fetchProvinces();
    provinceOptions.value = normalizeOptions(raw);
  } catch (e) {
    console.error('Failed to load provinces', e);
    provinceOptions.value = [];
  }
}

async function loadCities() {
  try {
    // Use spider module endpoints: /api/analytics/options/cities
    const raw = await fetchCities(selectedProvince.value || undefined);

    // raw is expected to be CityFilterItemOut[]
    const list = (raw || []) as CityFilterItemOut[];
    cityRawList.value = list;

    // Map to select options: label is city_name, value is city_id
    cityOptions.value = list.map((c) => ({
      label: c.city_name,
      value: c.city_id,
      city_id: c.city_id,
      city_name: c.city_name,
      province: c.province,
    }));
  } catch (e) {
    console.error('Failed to load cities', e);
    cityRawList.value = [];
    cityOptions.value = [];
  }
}

async function onProvinceChange() {
  selectedCity.value = '';
  currentPage.value = 1;
  await loadCities();
}

async function handleSearch() {
    loading.value = true;
    try {
        const c = cityOptions.value.find((x) => x.value === selectedCity.value);
        const cityName = c ? c.city_name : '';

        const res = await spider.listSights({
            page: currentPage.value,
            size: pageSize.value,
            province: selectedProvince.value || undefined,
            city_name: cityName || undefined
        });
        items.value = res.items;
        total.value = res.total;
    } catch (e) {
        console.error(e);
        alert('加载失败');
    } finally {
        loading.value = false;
    }
}

function onPageChange(page: number) {
    currentPage.value = page;
    handleSearch();
}

async function handleRunSpider() {
    if (!selectedCity.value) return;

    const c = cityOptions.value.find((x) => x.value === selectedCity.value);
    const cityName = c ? c.city_name : '';
    // Usually backend spider needs Chinese name "绍兴"
    
    spiderRunning.value = true;
    spiderMessage.value = `正在启动爬虫: ${cityName}...`;
    
    try {
        const res = await spider.runSpider({
            city: cityName,
            pages: 300
        });
        spiderMessage.value = `爬虫已启动 (PID: ${res.pid}) - ${res.message}`;
        
        // Optional: Auto refresh after some time?
        setTimeout(() => {
            spiderRunning.value = false; // Just enable button again after 3s to allow re-click
            spiderMessage.value += ' (后台运行中，请稍后点击搜索刷新数据)';
        }, 3000);
        
    } catch (e) {
        spiderMessage.value = "启动失败: " + String(e);
        spiderRunning.value = false;
    }
}
</script>

<style scoped>
/* Custom scrollbar styles if needed, though Tailwind handles overflow-auto well */
</style>
