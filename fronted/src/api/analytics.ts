import http from "./http";

// -----------------------------
// Types
// -----------------------------

export type CityHeatSortKey = "hot_index" | "heat_sum" | "comment_sum" | "sight_count";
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
  const { data } = await http.get<CityHeatSummaryItem[]>("/api/analytics/cities/heat-summary", {
    params,
  });
  return data;
}

/**
 * 省份热力图
 * GET /api/analytics/map/province-heat
 */
export async function fetchProvinceHeatMap(params?: {
  metric?: CityHeatSortKey;
}): Promise<NameValue[]> {
  const { data } = await http.get<NameValue[]>("/api/analytics/map/province-heat", {
    params,
  });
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

export default {
  fetchCityHeatSummary,
  fetchProvinceHeatMap,
  fetchCityCommentTrend,
};
