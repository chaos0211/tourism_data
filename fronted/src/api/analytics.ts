import http from "./http";

// -----------------------------
// Types
// -----------------------------

// 与后端 /api/analytics/cities/heat-summary sort 参数保持一致
export type CityHeatSortKey =
  | "hot_index"
  | "hot_index_100"
  | "heat_sum"
  | "comment_sum"
  | "sight_count";

export type TrendGranularity = "month" | "week" | "day";

export interface CityHeatSummaryItem {
  city_id: string;
  city_name: string;
  province?: string | null;

  sight_count: number;
  comment_sum: number;
  heat_sum: number;
  heat_avg: number;
  score_avg: number;
  hot_index: number;
  hot_index_100?: number;
}

export interface NameValue {
  name: string;
  value: number;
}

export interface CommentTrendItem {
  date: string;
  comment_count: number;
}

export interface CommentTrendResponse {
  city_id: string;
  granularity: TrendGranularity;
  months: number;
  items: CommentTrendItem[];
}

// 城市热度详情（用于解释“城市热度=哪些因子构成”）
export interface CityHeatDetailResponse {
  city_id: string;
  city_name: string;
  province?: string | null;

  // 统一口径热度指数（0-100）
  hot_index_100: number;

  // 各因子贡献（用于雷达图/条形图）
  components: {
    sight_count: number;
    comment_sum: number;
    heat_sum: number;
    heat_avg: number;
    score_avg: number;
  };

  // 原始聚合值（用于调试/论文表格）
  raw: {
    sight_count: number;
    comment_sum: number;
    heat_sum: number;
    heat_avg: number;
    score_avg: number;
    hot_index: number;
  };
}

// 省份 Top 城市榜单
export interface ProvinceTopCitiesResponse {
  province: string;
  limit: number;
  items: CityHeatSummaryItem[];
}

// -----------------------------
// Sight Heat Distribution (new)
// -----------------------------

/** 下拉框通用选项 */
export interface SelectOption {
  label: string;
  value: string;
}

/** 景点模糊搜索返回项 */
export interface SightOption {
  city_id: string;
  city_name?: string | null;
  province?: string | null;
  sight_id: number; // ctrip_id
  sight_name: string;
}

/** 分布分析维度（6 类页面会用到） */
export type SightHeatDim =
  | "comment_count"
  | "score"
  | "good_rate"
  | "bad_rate"
  | "distance_to_center"
  | "ticket_price";

/** 分布统计图数据项（桶统计结果） */
export interface SightHeatBucketItem {
  bucket: string; // 桶标签（例如："0-100"、"3-4"、"免费"等）
  count: number; // 桶内景点数量

  // y 轴指标（热度相关）
  heat_avg: number; // 桶内平均热度
  heat_sum?: number; // 桶内热度总和（可选）

  // 解释性字段（用于 tooltip / 表格）
  comment_sum?: number;
  score_avg?: number;
}

/** 分布分析接口输出 */
export interface SightHeatDistributionResponse {
  dim: SightHeatDim;
  city_ids?: string[] | null;
  province?: string | null;

  // 统计口径
  total: number;
  used: number;
  dropped: number;

  // 分桶结果
  items: SightHeatBucketItem[];
}

// -----------------------------
// API functions
// -----------------------------

/**
 * 城市热度榜单
 * GET /api/analytics/cities/heat-summary
 */
export async function fetchCityHeatSummary(params?: {
  limit?: number;
  sort?: CityHeatSortKey;
  province?: string;
}): Promise<CityHeatSummaryItem[]> {
  const { data } = await http.get<CityHeatSummaryItem[]>(
    "/api/analytics/cities/heat-summary",
    { params }
  );
  return data;
}

/**
 * 城市搜索选项（兼容旧页面命名）
 * 等价于 fetchCityOptions
 */
export async function fetchCitySearchOptions(params?: {
  province?: string;
}): Promise<SelectOption[]> {
  return fetchCityOptions(params);
}

/**
 * 城市热度榜单（用于右侧 TopN 展示，默认 Top5）
 * GET /api/analytics/cities/heat-ranking
 */
export async function fetchCityHeatRanking(params?: {
  limit?: number;
}): Promise<CityHeatSummaryItem[]> {
  const { data } = await http.get<CityHeatSummaryItem[]>(
    "/api/analytics/cities/heat-ranking",
    { params }
  );
  return data;
}

/**
 * 城市热度详情（用于解释热度构成）
 * GET /api/analytics/cities/{city_id}/heat-detail
 */
export async function fetchCityHeatDetail(
  cityId: string
): Promise<CityHeatDetailResponse> {
  if (!cityId) throw new Error("cityId is required");
  const { data } = await http.get<CityHeatDetailResponse>(
    `/api/analytics/cities/${encodeURIComponent(cityId)}/heat-detail`
  );
  return data;
}

/**
 * 省份热力图
 * GET /api/analytics/map/province-heat
 */
export async function fetchProvinceHeatMap(params?: {
  // 后端允许：hot_index / heat_sum / comment_sum / sight_count / hot_index_100
  metric?: CityHeatSortKey;
}): Promise<NameValue[]> {
  const { data } = await http.get<NameValue[]>(
    "/api/analytics/map/province-heat",
    { params }
  );
  return data;
}

/**
 * 城市评论趋势
 * GET /api/analytics/cities/{city_id}/comment-trend
 */
export async function fetchCityCommentTrend(
  cityId: string,
  params?: {
    granularity?: TrendGranularity;
    months?: number;
  }
): Promise<CommentTrendResponse> {
  if (!cityId) throw new Error("cityId is required");
  const { data } = await http.get<CommentTrendResponse>(
    `/api/analytics/cities/${encodeURIComponent(cityId)}/comment-trend`,
    { params }
  );
  return data;
}

/**
 * 省内 Top 城市（用于省份热力图点击后 drill-down）
 * GET /api/analytics/provinces/{province}/top-cities
 */
export async function fetchProvinceTopCities(
  province: string,
  params?: { limit?: number }
): Promise<ProvinceTopCitiesResponse> {
  if (!province) throw new Error("province is required");
  const { data } = await http.get<ProvinceTopCitiesResponse>(
    `/api/analytics/provinces/${encodeURIComponent(province)}/top-cities`,
    { params }
  );
  return data;
}

// -----------------------------
// New APIs for SightHeatDistribution.vue
// -----------------------------

/**
 * 省份下拉选项
 * GET /api/analytics/options/provinces
 */
export async function fetchProvinceOptions(): Promise<SelectOption[]> {
  const { data } = await http.get<SelectOption[]>(
    "/api/analytics/options/provinces"
  );
  return data;
}

/**
 * 城市下拉选项（按省份过滤）
 * GET /api/analytics/options/cities?province=xxx
 */
export async function fetchCityOptions(params?: {
  province?: string;
}): Promise<SelectOption[]> {
  const { data } = await http.get<SelectOption[]>(
    "/api/analytics/options/cities",
    { params }
  );
  return data;
}

/**
 * 景点模糊搜索（按 city_id 过滤）
 * GET /api/analytics/options/sights?city_id=xxx&q=xxx&limit=20
 */
export async function fetchSightOptions(params: {
  city_id: string;
  q?: string;
  limit?: number;
}): Promise<SightOption[]> {
  if (!params?.city_id) throw new Error("city_id is required");
  const { data } = await http.get<SightOption[]>(
    "/api/analytics/options/sights",
    { params }
  );
  return data;
}

/**
 * 景点热度分布分析（核心接口，支撑 6 个页面）
 * GET /api/analytics/sights/heat-distribution
 *
 * dim:
 *  - comment_count: 评论数量 -> 热度
 *  - score: 评分 -> 热度
 *  - good_rate: 好评率 -> 热度
 *  - bad_rate: 差评率 -> 热度
 *  - distance_to_center: 距离市中心 -> 热度
 *  - ticket_price: 门票价格 -> 热度
 */
export async function fetchSightHeatDistribution(params: {
  dim: SightHeatDim;

  // 联动筛选
  province?: string;
  city_ids?: string[]; // 多选城市（最多 3 个，由前端控制）
  city_id?: string; // 兼容旧逻辑（如传入则会自动合并到 city_ids）
  sight_id?: number;

  heat_min?: number; // 景点热度下限（0~10）
  heat_max?: number; // 景点热度上限（0~10）

  // 清洗/门槛
  min_comments?: number; // 例如：>=10
  ignore_zero_comments?: boolean; // true: 忽略 0 评论景点

  // 分桶配置（由后端决定，前端只透传）
  bins?: number; // 例如：10
}): Promise<SightHeatDistributionResponse> {
  if (!params?.dim) throw new Error("dim is required");
  // 兼容：如果仍传 city_id，则合并到 city_ids
  const normalizedParams = { ...params } as any;
  if (normalizedParams.city_id && !normalizedParams.city_ids) {
    normalizedParams.city_ids = [normalizedParams.city_id];
  } else if (normalizedParams.city_id && Array.isArray(normalizedParams.city_ids)) {
    if (!normalizedParams.city_ids.includes(normalizedParams.city_id)) {
      normalizedParams.city_ids = [...normalizedParams.city_ids, normalizedParams.city_id];
    }
  }
  // 去掉旧字段，避免后端参数冲突
  delete normalizedParams.city_id;
  const { data } = await http.get<SightHeatDistributionResponse>(
    "/api/analytics/sights/heat-distribution",
    {
      params: normalizedParams,
      // IMPORTANT: make array params use repeat format:
      // city_ids=wuhan145&city_ids=hangzhou14
      paramsSerializer: {
        serialize: (p: any) => {
          const sp = new URLSearchParams();
          Object.entries(p || {}).forEach(([k, v]) => {
            if (v === undefined || v === null) return;
            if (Array.isArray(v)) {
              v.forEach((x) => {
                if (x === undefined || x === null) return;
                sp.append(k, String(x));
              });
              return;
            }
            sp.append(k, String(v));
          });
          return sp.toString();
        },
      },
    }
  );
  return data;
}

export default {
  fetchCityHeatSummary,
  fetchCityHeatRanking,
  fetchProvinceHeatMap,
  fetchCityCommentTrend,
  fetchCityHeatDetail,
  fetchProvinceTopCities,

  // Sight heat distribution
  fetchProvinceOptions,
  fetchCityOptions,
  fetchCitySearchOptions,
  fetchSightOptions,
  fetchSightHeatDistribution,
};
