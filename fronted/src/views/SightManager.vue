<template>
  <div class="space-y-6">
    <!-- 顶部标题 + 操作按钮 -->
    <div
      class="flex flex-col md:flex-row md:items-center md:justify-between space-y-4 md:space-y-0"
    >
      <div>
        <h2 class="text-[clamp(1.5rem,3vw,2rem)] font-bold text-gray-800">
          城市景点
        </h2>
        <p class="text-gray-500 mt-1">
          管理、查看和维护已采集入库的城市景点数据
        </p>
      </div>
    </div>

    <!-- 筛选查询条件区 -->
    <!-- TODO: 这里可以拆成 <ProjectFilterBar /> 组件 -->
    <div class="bg-white rounded-xl shadow-card p-5 mb-2">
      <div class="flex flex-col md:flex-row gap-4">
        <div class="flex-grow">
          <label class="block text-sm font-medium text-gray-500 mb-1">
            景点名称关键字
          </label>
          <div class="relative">
            <i
              class="fas fa-search absolute left-3 top-1/2 transform -translate-y-1/2 text-gray-400"
            />
            <input
              v-model="filters.keyword"
              type="text"
              placeholder="请输入景点名称关键字"
              class="w-full pl-10 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all duration-300"
            />
          </div>
        </div>

        <div class="w-full md:w-48">
          <label class="block text-sm font-medium text-gray-500 mb-1">
            城市
          </label>
          <select
            v-model="filters.status"
            class="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all duration-300 bg-white"
          >
            <option value="">全部城市</option>
            <option value="beijing1">北京</option>
            <option value="shanghai2">上海</option>
            <option value="guangzhou152">广州</option>
            <option value="shenzhen26">深圳</option>
            <option value="chengdu104">成都</option>
          </select>
        </div>

        <div class="w-full md:w-64">
          <label class="block text-sm font-medium text-gray-500 mb-1">
            评分区间
          </label>
          <select
            v-model="filters.org"
            class="w-full px-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all duration-300 bg-white"
          >
            <option value="">全部评分</option>
            <option value="4.5+">4.5 及以上</option>
            <option value="4.0-4.5">4.0 - 4.5</option>
            <option value="3.0-4.0">3.0 - 4.0</option>
            <option value="<3.0">低于 3.0</option>
          </select>
        </div>

        <div class="w-full md:w-64">
          <label class="block text-sm font-medium text-gray-500 mb-1">
            门票价格
          </label>
          <div class="relative">
            <i
              class="fas fa-yen-sign absolute left-3 top-1/2 transform -translate-y-1/2 text-gray-400"
            />
            <input
              v-model="filters.dateRange"
              type="text"
              placeholder="例如：免费 / 0-50 / 50-100"
              class="w-full pl-10 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all duration-300"
            />
          </div>
        </div>

        <div class="flex items-end space-x-3">
          <button
            class="bg-primary hover:bg-primary/90 text-white px-6 py-2 rounded-lg flex items-center shadow-sm hover:shadow transition-all duration-300 text-sm"
            @click="applyFilters"
          >
            <i class="fas fa-search mr-2" />
            <span>查询</span>
          </button>
          <button
            class="bg-white border border-gray-200 hover:bg-gray-50 text-gray-700 px-6 py-2 rounded-lg flex items-center shadow-sm hover:shadow transition-all duration-300 text-sm"
            @click="resetFilters"
          >
            <i class="fas fa-sync-alt mr-2" />
            <span>重置</span>
          </button>
        </div>
      </div>
    </div>

    <!-- 项目概览统计卡片区 -->

    <!-- 景点列表表格区 -->
    <ProjectList
      :projects="filteredProjects"
      :total="total"
      :page="page"
      :page-size="pageSize"
      @change-page="handlePageChange"
      @view="openDetailModal"
    />

  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, onMounted } from 'vue'
import { apiListProjects } from '@/api/projects'
import ProjectList from '@/components/charts/ProjectList.vue'

type ProjectStatus = 'inProgress' | 'completed' | 'reviewing' | 'rejected'

interface Project {
  id: number
  name: string
  organization: string
  targetAmount: number
  raisedAmount: number
  status: ProjectStatus
  createdAt: string
  blockchainInfo: '已上链' | '待上链'
  blockHeight?: number | ''
}

const projects = ref<Project[]>([])
const page = ref(1)
const pageSize = ref(5)
const total = ref(0)


const loadProjects = async () => {
  const res = await apiListProjects({ page: page.value, limit: pageSize.value })
  // 后端返回格式 { items, total }
  projects.value = res.items.map((p: any) => ({
    id: p.id,
    name: p.title,
    organization: p.org_name || '',
    targetAmount: Number(p.target_amount || 0),
    raisedAmount: Number(p.raised_amount || 0),
    status:
      p.status === 'ONGOING' || p.status === 'PENDING'
        ? 'inProgress'
        : p.status === 'FINISHED'
        ? 'completed'
        : 'rejected',
    createdAt: p.created_at?.slice(0, 10) || '',
    blockchainInfo: p.chain_status === 'FULL' ? '已上链' : '待上链',
    blockHeight: p.block_height || ''
  }))
  total.value = res.total
}

onMounted(() => loadProjects())

const filters = reactive({
  keyword: '',
  status: '',
  org: '',
  dateRange: ''
})

const filteredProjects = computed(() => {
  return projects.value.filter((p: any) => {
    const nameMatch = filters.keyword
      ? p.name?.toLowerCase().includes(filters.keyword.toLowerCase())
      : true
    // 城市筛选
    const cityMatch = filters.status
      ? (p.cityId === filters.status || p.city_id === filters.status)
      : true
    // 评分区间筛选
    let scoreMatch = true
    if (filters.org && typeof p.score === 'number') {
      const score = p.score
      if (filters.org === '4.5+') scoreMatch = score >= 4.5
      else if (filters.org === '4.0-4.5') scoreMatch = score >= 4.0 && score < 4.5
      else if (filters.org === '3.0-4.0') scoreMatch = score >= 3.0 && score < 4.0
      else if (filters.org === '<3.0') scoreMatch = score < 3.0
    }
    // 如果没有score字段，认为匹配
    // 门票价格筛选
    const priceMatch = filters.dateRange
      ? (typeof p.price === 'string' && p.price.includes(filters.dateRange))
      : true
    return nameMatch && cityMatch && scoreMatch && priceMatch
  })
})

const handlePageChange = (newPage: number) => {
  page.value = newPage
  // TODO: 后续接入后端接口时，在这里根据 newPage 请求新数据
}

const applyFilters = () => {
  // 这里只是触发 computed 重新计算，真实项目一般会调 API
}

const resetFilters = () => {
  filters.keyword = ''
  filters.status = ''
  filters.org = ''
  filters.dateRange = ''
}
</script>