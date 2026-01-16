<template>
  <div class="bg-neutral-100 text-neutral-700 min-h-screen flex flex-col">
    <!-- Header -->
    <header class="bg-white shadow-sm sticky top-0 z-30">
      <div class="container mx-auto px-4 py-3 flex items-center justify-between">


      </div>
    </header>

    <!-- Main -->
    <main class="flex-1 container mx-auto px-4 py-5">
      <!-- Filters -->
      <div class="bg-white rounded-lg shadow-card p-4 mb-5">
        <form class="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-4 gap-4" @submit.prevent="onSubmit" @reset="onReset">
          <div class="space-y-2">
            <label class="block text-sm font-medium text-neutral-500">城市</label>
            <div class="relative">
              <select
                v-model="filters.city"
                class="w-full px-3 py-2 border border-neutral-200 rounded-lg appearance-none bg-white focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all"
              >
                <option value="">全部城市</option>
                <option value="shanghai">上海</option>
                <option value="beijing">北京</option>
                <option value="guangzhou">广州</option>
                <option value="shenzhen">深圳</option>
                <option value="hangzhou">杭州</option>
                <option value="chengdu">成都</option>
                <option value="chongqing">重庆</option>
              </select>
              <div class="absolute inset-y-0 right-0 flex items-center px-3 pointer-events-none text-neutral-400">
                <i class="fas fa-chevron-down text-xs"></i>
              </div>
            </div>
          </div>

          <div class="space-y-2">
            <label class="block text-sm font-medium text-neutral-500">景点</label>
            <div class="relative">
              <input
                v-model.trim="filters.sight"
                type="text"
                placeholder="请输入景点名称"
                class="w-full px-3 py-2 border border-neutral-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all pr-10"
              />
              <div class="absolute inset-y-0 right-0 flex items-center px-3 pointer-events-none text-neutral-400">
                <i class="fas fa-search"></i>
              </div>
            </div>
          </div>

          <div class="space-y-2">
            <label class="block text-sm font-medium text-neutral-500">评分区间</label>
            <div class="relative">
              <select
                v-model="filters.scoreRange"
                class="w-full px-3 py-2 border border-neutral-200 rounded-lg appearance-none bg-white focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all"
              >
                <option value="">全部评分</option>
                <option value="5">5分 (极好)</option>
                <option value="4-5">4-5分 (很好)</option>
                <option value="3-4">3-4分 (一般)</option>
                <option value="2-3">2-3分 (较差)</option>
                <option value="0-2">0-2分 (很差)</option>
              </select>
              <div class="absolute inset-y-0 right-0 flex items-center px-3 pointer-events-none text-neutral-400">
                <i class="fas fa-chevron-down text-xs"></i>
              </div>
            </div>
          </div>




          <div class="space-y-2">
            <label class="block text-sm font-medium text-neutral-500">消费评价</label>
            <div class="relative">
              <select
                v-model="filters.consumed"
                class="w-full px-3 py-2 border border-neutral-200 rounded-lg appearance-none bg-white focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary transition-all"
              >
                <option value="">全部评价</option>
                <option value="consumed">仅消费后评价</option>
                <option value="unconsumed">仅未消费评价</option>
              </select>
              <div class="absolute inset-y-0 right-0 flex items-center px-3 pointer-events-none text-neutral-400">
                <i class="fas fa-chevron-down text-xs"></i>
              </div>
            </div>
          </div>

          <div class="flex items-end space-x-3">
            <button
              type="submit"
              class="flex-1 bg-primary hover:bg-primary/90 text-white font-medium py-2 px-4 rounded-lg transition-bg flex items-center justify-center"
            >
              <i class="fas fa-search mr-2"></i>
              查询
            </button>
            <button
              type="reset"
              class="flex-1 bg-white border border-neutral-200 hover:bg-neutral-50 text-neutral-600 font-medium py-2 px-4 rounded-lg transition-bg flex items-center justify-center"
            >
              <i class="fas fa-sync-alt mr-2"></i>
              重置
            </button>
          </div>
        </form>
      </div>

      <!-- Content -->
      <div class="flex flex-col lg:flex-row gap-5">
        <!-- Left: comment list -->
        <div class="lg:w-2/5 bg-white rounded-lg shadow-card overflow-hidden flex flex-col h-[calc(100vh-240px)]">
          <div class="p-4 border-b border-neutral-200 flex justify-between items-center">
            <h2 class="font-semibold text-neutral-700">评论列表</h2>
            <div class="flex items-center space-x-2">
              <span class="text-sm text-neutral-500">排序:</span>
              <select
                v-model="filters.sort"
                class="text-sm border-none bg-transparent focus:outline-none focus:ring-0 text-neutral-700"
              >
                <option value="time-desc">时间倒序</option>
                <option value="hot">热度排序</option>
                <option value="score-desc">评分从高到低</option>
                <option value="score-asc">评分从低到高</option>
              </select>
            </div>
          </div>

          <div class="flex-1 overflow-y-auto scrollbar-hide p-2">
            <div
              v-for="(c, idx) in commentList"
              :key="c.id"
              class="comment-item cursor-pointer rounded-lg p-3 mb-2 hover:bg-neutral-50 transition-bg border-l-4 group"
              :class="idx === selectedIndex ? 'border-primary bg-primary/5' : 'border-transparent hover:border-primary/30'"
              @click="selectComment(idx)"
            >
              <div class="flex justify-between items-start mb-2">
                <div class="flex items-center space-x-2">
                  <img
                    :src="c.userAvatar"
                    alt="用户头像"
                    class="w-9 h-9 rounded-full object-cover border border-neutral-200"
                  />
                  <div>
                    <h3 class="font-medium text-neutral-700">{{ c.userNameMasked }}</h3>
                    <div class="flex items-center mt-1">
                      <div class="flex text-warning text-xs">
                        <i v-for="n in 5" :key="n" :class="starIconClass(c.score, n)"></i>
                      </div>
                      <span class="text-xs text-neutral-500 ml-2">{{ c.score.toFixed(1) }}分</span>
                    </div>
                  </div>
                </div>
                <span class="text-xs text-neutral-400 whitespace-nowrap">{{ c.date }}</span>
              </div>

              <p class="text-sm text-neutral-600 line-clamp-2 mb-3 text-balance">
                {{ c.preview }}
              </p>

              <div class="flex items-center justify-between text-xs text-neutral-400">
                <div class="flex items-center space-x-4">
                  <span class="flex items-center hover:text-primary transition-bg cursor-pointer">
                    <i class="fas fa-thumbs-up mr-1"></i>
                    {{ c.likes }}
                  </span>
                  <span class="flex items-center hover:text-primary transition-bg cursor-pointer">
                    <i class="fas fa-comment-dots mr-1"></i>
                    {{ c.replies }}
                  </span>
                </div>
                <span
                  class="px-2 py-0.5 rounded-full text-[10px]"
                  :class="c.consumed ? 'bg-success/10 text-success' : 'bg-neutral-100 text-neutral-500'"
                >
                  {{ c.consumed ? '消费后评价' : '未消费评价' }}
                </span>
              </div>
            </div>
          </div>

          <div class="p-4 border-t border-neutral-200 flex items-center justify-between">
            <div class="text-sm text-neutral-500">共 {{ totalCount }} 条评论</div>
            <div class="flex items-center space-x-1">
              <button
                class="w-8 h-8 flex items-center justify-center rounded border border-neutral-200 text-neutral-400 hover:border-primary hover:text-primary transition-bg disabled:opacity-50 disabled:cursor-not-allowed"
                :disabled="page === 1"
                @click="prevPage"
                type="button"
              >
                <i class="fas fa-chevron-left text-xs"></i>
              </button>
              <button
                v-for="p in pagesToShow"
                :key="p"
                class="w-8 h-8 flex items-center justify-center rounded border transition-bg"
                :class="p === page ? 'border-primary bg-primary text-white' : 'border-neutral-200 hover:border-primary hover:text-primary'"
                type="button"
                @click="goPage(p)"
              >
                {{ p }}
              </button>
              <button
                class="w-8 h-8 flex items-center justify-center rounded border border-neutral-200 text-neutral-500 hover:border-primary hover:text-primary transition-bg"
                type="button"
                @click="nextPage"
              >
                <i class="fas fa-chevron-right text-xs"></i>
              </button>
            </div>
          </div>
        </div>

        <!-- Right: detail -->
        <div class="lg:w-3/5 bg-white rounded-lg shadow-card overflow-hidden flex flex-col h-[calc(100vh-240px)]">
          <div class="p-4 border-b border-neutral-200 bg-primary/5">
            <div class="flex flex-col md:flex-row md:items-center justify-between">
              <div>
                <h2 class="text-lg font-semibold text-neutral-700 flex items-center">
                  <i class="fas fa-map-marker-alt text-primary mr-2"></i>
                  {{ selectedSight.name }}
                </h2>
                <div class="flex items-center mt-1 text-sm text-neutral-500">
                  <span class="flex items-center mr-4">
                    <i class="fas fa-map-pin mr-1"></i>
                    {{ selectedSight.cityName }}
                  </span>
                  <div class="flex items-center">
                    <div class="flex text-warning mr-1">
                      <i v-for="n in 5" :key="n" :class="starIconClass(selectedSight.score, n)"></i>
                    </div>
                    <span>{{ selectedSight.score.toFixed(1) }}分 ({{ selectedSight.totalReviews.toLocaleString() }}条评价)</span>
                  </div>
                </div>
              </div>
              <div class="mt-3 md:mt-0 flex items-center space-x-3">
                <button
                  class="bg-white border border-neutral-200 hover:bg-neutral-50 text-neutral-600 font-medium py-1.5 px-3 rounded-lg transition-bg flex items-center text-sm"
                  type="button"
                >
                  <i class="fas fa-external-link-alt mr-2"></i>
                  景点详情
                </button>
                <button
                  class="bg-primary hover:bg-primary/90 text-white font-medium py-1.5 px-3 rounded-lg transition-bg flex items-center text-sm"
                  type="button"
                >
                  <i class="fas fa-chart-pie mr-2"></i>
                  分析报告
                </button>
              </div>
            </div>
          </div>

          <div class="flex-1 overflow-y-auto scrollbar-hide p-5">
            <!-- Comment detail card -->
            <div class="bg-white rounded-lg shadow-card p-5 mb-6 border border-neutral-100">
              <div class="flex items-start mb-4">
                <img
                  :src="selectedComment.userAvatar"
                  alt="用户头像"
                  class="w-12 h-12 rounded-full object-cover border border-neutral-200 mr-4"
                />
                <div>
                  <div class="flex items-center">
                    <h3 class="font-medium text-neutral-700 text-base">{{ selectedComment.userNameMasked }}</h3>
                    <span
                      class="ml-2 px-2 py-0.5 rounded-full text-xs"
                      :class="selectedComment.consumed ? 'bg-success/10 text-success' : 'bg-neutral-100 text-neutral-500'"
                    >
                      {{ selectedComment.consumed ? '消费后评价' : '未消费评价' }}
                    </span>
                  </div>
                  <div class="flex items-center mt-1">
                    <div class="flex text-warning">
                      <i v-for="n in 5" :key="n" :class="starIconClass(selectedComment.score, n)"></i>
                    </div>
                    <span class="text-sm text-neutral-500 ml-2">{{ selectedComment.score.toFixed(1) }}分</span>
                    <span class="text-sm text-neutral-400 ml-4">发表于 {{ selectedComment.date }}</span>
                  </div>
                </div>
              </div>

              <div class="mb-5">
                <h4 class="text-neutral-700 font-medium mb-3">评论正文</h4>
                <p class="text-neutral-600 leading-relaxed whitespace-pre-line">{{ selectedComment.fullText }}</p>
              </div>

              <div class="mb-5" v-if="selectedComment.images.length">
                <h4 class="text-neutral-700 font-medium mb-3">评论图片</h4>
                <div class="grid grid-cols-3 gap-3">
                  <img
                    v-for="(img, i) in selectedComment.images"
                    :key="img + i"
                    :src="img"
                    alt="评论图片"
                    class="rounded-lg w-full h-40 object-cover cursor-pointer hover:opacity-90 transition-opacity"
                  />
                </div>
              </div>

              <div class="flex flex-wrap gap-2 mb-5">
                <span
                  v-for="t in selectedComment.tags"
                  :key="t"
                  class="bg-neutral-100 text-neutral-600 text-xs px-3 py-1 rounded-full"
                >
                  {{ t }}
                </span>
              </div>

              <div class="flex items-center justify-between pt-4 border-t border-neutral-100">
                <div class="flex items-center space-x-6">
                  <button class="flex items-center text-neutral-500 hover:text-primary transition-bg" type="button">
                    <i class="fas fa-thumbs-up mr-2"></i>
                    <span>{{ selectedComment.likes }}</span>
                  </button>
                  <button class="flex items-center text-neutral-500 hover:text-primary transition-bg" type="button">
                    <i class="fas fa-comment-dots mr-2"></i>
                    <span>{{ selectedComment.replies }}</span>
                  </button>
                  <button class="flex items-center text-neutral-500 hover:text-primary transition-bg" type="button">
                    <i class="fas fa-bookmark-o mr-2"></i>
                    <span>收藏</span>
                  </button>
                </div>
                <div class="flex items-center space-x-3">
                  <button class="text-xs text-neutral-500 hover:text-primary transition-bg" type="button">
                    <i class="fas fa-flag mr-1"></i>
                    标记
                  </button>
                  <button class="text-xs text-neutral-500 hover:text-primary transition-bg" type="button">
                    <i class="fas fa-share-alt mr-1"></i>
                    分享
                  </button>
                </div>
              </div>
            </div>

            <!-- Quick analysis (kept as UI only; chart init is optional) -->
            <div class="bg-white rounded-lg shadow-card p-5">
              <h3 class="text-lg font-semibold text-neutral-700 mb-4 flex items-center">
                <i class="fas fa-lightbulb text-warning mr-2"></i>
                快速分析
              </h3>

              <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div class="bg-neutral-50 rounded-lg p-4">
                  <h4 class="text-sm font-medium text-neutral-500 mb-3">情感判定</h4>
                  <div class="flex items-center justify-between">
                    <div class="flex flex-col">
                      <span class="text-2xl font-semibold text-success">积极</span>
                      <span class="text-xs text-neutral-400 mt-1">情感倾向分析</span>
                    </div>
                    <div class="w-20 h-20">
                      <div ref="sentimentEl" class="w-20 h-20"></div>
                    </div>
                  </div>
                  <div class="mt-4">
                    <div class="flex justify-between text-xs mb-1">
                      <span class="text-neutral-500">积极</span>
                      <span class="text-success font-medium">78%</span>
                    </div>
                    <div class="w-full bg-neutral-200 rounded-full h-1.5">
                      <div class="bg-success h-1.5 rounded-full" style="width: 78%"></div>
                    </div>

                    <div class="flex justify-between text-xs mb-1 mt-3">
                      <span class="text-neutral-500">中性</span>
                      <span class="text-warning font-medium">15%</span>
                    </div>
                    <div class="w-full bg-neutral-200 rounded-full h-1.5">
                      <div class="bg-warning h-1.5 rounded-full" style="width: 15%"></div>
                    </div>

                    <div class="flex justify-between text-xs mb-1 mt-3">
                      <span class="text-neutral-500">消极</span>
                      <span class="text-danger font-medium">7%</span>
                    </div>
                    <div class="w-full bg-neutral-200 rounded-full h-1.5">
                      <div class="bg-danger h-1.5 rounded-full" style="width: 7%"></div>
                    </div>
                  </div>
                </div>

                <div class="bg-neutral-50 rounded-lg p-4">
                  <h4 class="text-sm font-medium text-neutral-500 mb-3">可疑刷评标记</h4>
                  <div class="space-y-3">
                    <div class="flex items-center justify-between">
                      <div class="flex items-center">
                        <div class="w-8 h-8 rounded-full bg-success/10 flex items-center justify-center text-success mr-3">
                          <i class="fas fa-check"></i>
                        </div>
                        <span class="text-sm">文本长度正常</span>
                      </div>
                      <i class="fas fa-check-circle text-success"></i>
                    </div>
                    <div class="flex items-center justify-between">
                      <div class="flex items-center">
                        <div class="w-8 h-8 rounded-full bg-success/10 flex items-center justify-center text-success mr-3">
                          <i class="fas fa-check"></i>
                        </div>
                        <span class="text-sm">无重复内容</span>
                      </div>
                      <i class="fas fa-check-circle text-success"></i>
                    </div>
                    <div class="flex items-center justify-between">
                      <div class="flex items-center">
                        <div class="w-8 h-8 rounded-full bg-warning/10 flex items-center justify-center text-warning mr-3">
                          <i class="fas fa-exclamation"></i>
                        </div>
                        <span class="text-sm">图片相似度较高</span>
                      </div>
                      <i class="fas fa-exclamation-circle text-warning"></i>
                    </div>
                    <div class="flex items-center justify-between">
                      <div class="flex items-center">
                        <div class="w-8 h-8 rounded-full bg-success/10 flex items-center justify-center text-success mr-3">
                          <i class="fas fa-check"></i>
                        </div>
                        <span class="text-sm">用户行为正常</span>
                      </div>
                      <i class="fas fa-check-circle text-success"></i>
                    </div>
                  </div>
                  <div class="mt-4 p-3 bg-warning/5 border border-warning/20 rounded-lg">
                    <div class="flex items-start">
                      <i class="fas fa-info-circle text-warning mt-0.5 mr-2"></i>
                      <div>
                        <p class="text-xs text-neutral-600">该评论存在轻微可疑特征，图片相似度较高，但整体判断为正常评论。</p>
                      </div>
                    </div>
                  </div>
                </div>

                <div class="bg-neutral-50 rounded-lg p-4 md:col-span-2">
                  <h4 class="text-sm font-medium text-neutral-500 mb-4">关键词/高频词分析</h4>
                  <div class="flex flex-wrap gap-3 mb-5">
                    <div
                      v-for="kw in keywordTags"
                      :key="kw"
                      class="px-3 py-2 bg-primary/10 text-primary rounded-lg text-sm"
                    >
                      {{ kw }}
                    </div>
                  </div>
                  <div class="h-40">
                    <div ref="keywordsEl" class="h-40"></div>
                  </div>
                </div>

              </div>
            </div>
          </div>
        </div>
      </div>
    </main>

    <!-- Footer -->


    <!-- Floating buttons -->
    <div class="fixed bottom-5 right-5 flex flex-col space-y-3 z-20">
      <button class="w-12 h-12 bg-primary hover:bg-primary/90 text-white rounded-full shadow-lg flex items-center justify-center transition-all hover:scale-105" type="button">
        <i class="fas fa-download"></i>
      </button>
      <button class="w-12 h-12 bg-white hover:bg-neutral-50 text-neutral-700 rounded-full shadow-lg flex items-center justify-center transition-all hover:scale-105" type="button">
        <i class="fas fa-plus"></i>
      </button>
      <button class="w-12 h-12 bg-white hover:bg-neutral-50 text-neutral-700 rounded-full shadow-lg flex items-center justify-center transition-all hover:scale-105" type="button">
        <i class="fas fa-question-circle"></i>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue';

// If your project already provides echarts globally, you can remove this import.
// Otherwise, install: npm i echarts
import * as echarts from 'echarts';

type CommentItem = {
  id: string;
  userNameMasked: string;
  userAvatar: string;
  score: number;
  date: string;
  preview: string;
  fullText: string;
  likes: number;
  replies: number;
  consumed: boolean;
  images: string[];
  tags: string[];
};

type SightInfo = {
  name: string;
  cityName: string;
  score: number;
  totalReviews: number;
};

const ui = reactive({
  userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/6d33e26dcf176402eb4ccdf00abde119.png'
});

const filters = reactive({
  city: '',
  sight: '',
  scoreRange: '',
  timeRange: 'all',
  keyword: '',
  sentiment: '',
  consumed: '',
  sort: 'time-desc'
});

// Mock data copied/adapted from 用例图生成器.html layout
const commentList = ref<CommentItem[]>([
  {
    id: 'c1',
    userNameMasked: '用***游',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 4.5,
    date: '2023-10-15',
    preview: '上海迪士尼乐园真的太好玩了！项目很丰富，虽然排队时间有点长，但是体验非常棒。特别是晚上的烟花表演，太震撼了！强烈推荐带孩子来玩。',
    fullText:
      '上海迪士尼乐园真的太好玩了！项目很丰富，虽然排队时间有点长，但是体验非常棒。\n\n特别是晚上的烟花表演，太震撼了！强烈推荐带孩子来玩。',
    likes: 128,
    replies: 32,
    consumed: true,
    images: [],
    tags: ['体验丰富', '烟花表演', '适合亲子']
  },
  {
    id: 'c2',
    userNameMasked: '旅***客',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 4.0,
    date: '2023-10-14',
    preview: '长城的景色非常壮观，站在上面可以感受到历史的厚重。不过游客真的太多了，建议早点去或者选择非周末时间。另外，景区的指示牌不是很清晰，容易迷路。',
    fullText:
      '长城的景色非常壮观，站在上面可以感受到历史的厚重。我们是周末去的，游客真的太多了，建议大家如果有条件的话尽量选择工作日去。\n\n景区的设施还算完善，有很多休息区和卫生间。不过，餐饮价格偏高，一瓶矿泉水要10元，建议大家可以自己带一些水和零食。\n\n我们选择了乘坐缆车上下，节省了不少体力。缆车票价有点贵，但是考虑到爬长城确实很消耗体力，还是值得的。\n\n另外，景区的指示牌不是很清晰，我们有好几次都差点走错路。希望景区能够改进一下这方面的问题。\n\n总的来说，八达岭长城还是非常值得一去的，毕竟是世界文化遗产，能够亲身感受一下古代劳动人民的智慧和汗水，是一种很特别的体验。',
    likes: 96,
    replies: 18,
    consumed: true,
    images: [
      'https://design.gemcoder.com/staticResource/echoAiSystemImages/b3985a1bab9e06c6e1b72afa12bd5a45.png',
      'https://design.gemcoder.com/staticResource/echoAiSystemImages/fc858dfa5ab52e3fcf08f2ef129654dd.png',
      'https://design.gemcoder.com/staticResource/echoAiSystemImages/e4777e0e9829cae20c3af9784b30a53a.png'
    ],
    tags: ['景色壮观', '游客较多', '设施完善', '价格偏高', '值得一去']
  },
  {
    id: 'c3',
    userNameMasked: '探***家',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 3.0,
    date: '2023-10-12',
    preview: '西湖的景色确实很美，但是景区管理有待提高。游船服务态度一般，价格也偏高。另外，节假日游客太多，影响游览体验。建议错峰出行。',
    fullText:
      '西湖的景色确实很美，但是景区管理有待提高。\n\n游船服务态度一般，价格也偏高。\n\n节假日游客太多，影响游览体验。建议错峰出行。',
    likes: 74,
    replies: 24,
    consumed: true,
    images: [],
    tags: ['景色很美', '管理待提升', '游客多', '建议错峰']
  },
  {
    id: 'c4',
    userNameMasked: '风***子',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 5.0,
    date: '2023-10-10',
    preview: '张家界国家森林公园的景色简直是仙境！山峰奇特，云雾缭绕，非常壮观。玻璃栈道虽然有点吓人，但是体验很刺激。景区内的环保车很方便，工作人员服务态度也很好。',
    fullText:
      '张家界国家森林公园的景色简直是仙境！\n\n山峰奇特，云雾缭绕，非常壮观。\n\n玻璃栈道有点吓人，但很刺激。\n\n环保车方便，工作人员服务也很好。',
    likes: 215,
    replies: 47,
    consumed: true,
    images: [],
    tags: ['仙境', '壮观', '刺激', '服务好']
  },
  {
    id: 'c5',
    userNameMasked: '云***游',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 2.0,
    date: '2023-10-08',
    preview: '这次去兵马俑的体验不是很好。导游讲解很敷衍，一直在催促我们快点走。景区内的指示牌不清晰，很容易迷路。而且门票价格偏高，感觉性价比不高。',
    fullText:
      '这次去兵马俑的体验不是很好。\n\n导游讲解很敷衍，一直催促我们快点走。\n\n指示牌不清晰，很容易迷路。\n\n门票价格偏高，性价比不高。',
    likes: 56,
    replies: 31,
    consumed: true,
    images: [],
    tags: ['讲解敷衍', '指示牌不清晰', '价格偏高']
  },
  {
    id: 'c6',
    userNameMasked: '海***豚',
    userAvatar: 'https://design.gemcoder.com/staticResource/echoAiSystemImages/eff17416eaddf943c197bba7f136ded4.png',
    score: 4.0,
    date: '2023-10-05',
    preview: '三亚的海滩真的很美，海水清澈见底。酒店的服务也很好，房间干净整洁。唯一的不足是餐饮价格偏高，而且有些景点的商业化太严重，影响了自然景观的美感。',
    fullText:
      '三亚的海滩真的很美，海水清澈见底。\n\n酒店服务很好，房间干净整洁。\n\n餐饮价格偏高，有些景点商业化严重，影响自然美感。',
    likes: 143,
    replies: 29,
    consumed: false,
    images: [],
    tags: ['海水清澈', '服务好', '餐饮偏贵', '商业化']
  }
]);

const totalCount = computed(() => 128);
const page = ref(1);
const pagesToShow = computed(() => [1, 2, 3, 4, 5]);

const selectedIndex = ref(1);
const selectedComment = computed(() => commentList.value[selectedIndex.value] ?? commentList.value[0]);

const selectedSight = reactive<SightInfo>({
  name: '八达岭长城',
  cityName: '北京市',
  score: 4.5,
  totalReviews: 12345
});

const keywordTags = ref<string[]>(['长城', '景色', '游客', '壮观', '体验', '设施', '价格', '值得', '历史', '体力', '指示牌', '建议']);

const similarComments = ref([
  {
    id: 's1',
    similarity: 92,
    date: '2023-10-10',
    score: 4.0,
    text: '长城的景色非常壮观，站在上面可以感受到历史的厚重。不过游客真的太多了，建议早点去或者选择非周末时间。另外，景区的指示牌不是很清晰，容易迷路。'
  },
  {
    id: 's2',
    similarity: 87,
    date: '2023-10-05',
    score: 4.5,
    text: '八达岭长城真的很值得一去，景色壮观，历史感浓厚。我们是周末去的，游客很多，排队时间较长。建议大家可以选择工作日去，体验会更好一些。'
  },
  {
    id: 's3',
    similarity: 83,
    date: '2023-09-28',
    score: 3.0,
    text: '长城的景色确实不错，但是景区管理有待提高。游客太多，很多地方都很拥挤。另外，餐饮价格偏高，性价比不是很高。建议景区能够加强管理，提升游客体验。'
  }
]);

function selectComment(idx: number) {
  selectedIndex.value = idx;
  // In real API mode, you can fetch detail here.
}

function onSubmit() {
  // Placeholder: connect to API later
  // You can trigger list refresh and then set selectedIndex to 0.
}

function onReset() {
  filters.city = '';
  filters.sight = '';
  filters.scoreRange = '';
  filters.timeRange = 'all';
  filters.keyword = '';
  filters.sentiment = '';
  filters.consumed = '';
  filters.sort = 'time-desc';
}

function prevPage() {
  page.value = Math.max(1, page.value - 1);
}
function nextPage() {
  page.value += 1;
}
function goPage(p: number) {
  page.value = p;
}

function starIconClass(score: number, position: number): string {
  // position: 1..5
  const full = Math.floor(score);
  const half = score - full >= 0.5;
  if (position <= full) return 'fas fa-star';
  if (position === full + 1 && half) return 'fas fa-star-half-alt';
  return 'far fa-star';
}

// ECharts refs
const sentimentEl = ref<HTMLDivElement | null>(null);
const keywordsEl = ref<HTMLDivElement | null>(null);

let sentimentChart: echarts.ECharts | null = null;
let keywordsChart: echarts.ECharts | null = null;

function initCharts() {
  if (sentimentEl.value) {
    sentimentChart?.dispose();
    sentimentChart = echarts.init(sentimentEl.value);
    sentimentChart.setOption({
      series: [
        {
          type: 'pie',
          radius: ['80%', '90%'],
          avoidLabelOverlap: false,
          label: { show: false },
          labelLine: { show: false },
          data: [
            { value: 78, name: '积极', itemStyle: { color: '#00B42A' } },
            { value: 15, name: '中性', itemStyle: { color: '#FF7D00' } },
            { value: 7, name: '消极', itemStyle: { color: '#F53F3F' } }
          ]
        }
      ]
    });
  }

  if (keywordsEl.value) {
    keywordsChart?.dispose();
    keywordsChart = echarts.init(keywordsEl.value);
    keywordsChart.setOption({
      grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
      xAxis: {
        type: 'value',
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { lineStyle: { color: '#f0f0f0' } }
      },
      yAxis: {
        type: 'category',
        data: ['长城', '景色', '游客', '壮观', '体验', '设施', '价格', '值得'],
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: '#4E5969' }
      },
      series: [
        {
          name: '出现频率',
          type: 'bar',
          data: [128, 96, 85, 78, 65, 58, 52, 48],
          itemStyle: {
            color: new (echarts as any).graphic.LinearGradient(0, 0, 1, 0, [
              { offset: 0, color: '#165DFF' },
              { offset: 1, color: '#4080FF' }
            ]),
            borderRadius: [0, 4, 4, 0]
          },
          barWidth: 16
        }
      ]
    });
  }
}

onMounted(async () => {
  await nextTick();
  initCharts();
  window.addEventListener('resize', () => {
    sentimentChart?.resize();
    keywordsChart?.resize();
  });
});

watch(selectedIndex, async () => {
  // Keep charts consistent if you change them based on comment later
  await nextTick();
  initCharts();
});
</script>

<style scoped>
/* Keep this file style-light: Tailwind handles most styles.
   If you rely on line-clamp utilities, ensure your Tailwind config includes it. */
</style>
