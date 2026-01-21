
import http from "./http";

// -----------------------------
// Types (minimal, aligned with backend schemas)
// -----------------------------

export interface ProvinceOut {
  name: string;
}

export interface CityOut {
  city_id: string;
  city_name: string;
  province?: string | null;
}

export interface SightListItemOut {
  sight_id: number;
  ctrip_id?: number | null;
  name: string;
  city_id?: string | null;
  city_name?: string | null;
  province?: string | null;
  heat_score: number;
  score: number;
  comment_count_all: number;
  cover_img?: string | null;
  images: string[];
}

export interface SightDetailOut {
  sight_id: number;
  ctrip_id?: number | null;
  name: string;
  city_id?: string | null;
  city_name?: string | null;
  province?: string | null;
  heat_score: number;
  score: number;
  comment_count_all: number;
  address?: string | null;
  intro?: string | null;
  images: string[];
}

export interface CommentItemOut {
  id: number;
  city_id?: string | null;
  sight_id?: number | null;
  user_name?: string | null;
  user_score?: number | null;
  content: string;
  comment_date?: string | null;
  address_ip?: string | null;
  img_urls: string[];
  sentiment_label?: string | null;
}

export interface CommentPageOut {
  total: number;
  page: number;
  page_size: number;
  items: CommentItemOut[];
}

export interface FetchCommentsIn {
  max_comments?: number; // default 3000
  min_trigger?: number; // default 200
  near_ratio?: number; // default 0.8
}

export interface FetchCommentsOut {
  action: "skipped" | "started";
  reason: string;
  stored_count: number;
  target_count: number;
  total_comments: number;
}

export interface AnalyzeIn {
  max_samples?: number; // default 3000
  min_samples?: number; // default 50
}

export interface EmotionDist {
  positive: number;
  neutral: number;
  negative: number;
  total: number;
}

export interface WordCloudItem {
  word: string;
  weight: number;
}

export interface HighValueComment {
  id: number;
  user_score?: number | null;
  sentiment_label?: string | null;
  comment_date?: string | null;
  content: string;
}

export interface AnalyzeOut {
  sight_id: number;
  sample_count: number;
  insufficient: boolean;
  emotion_dist: EmotionDist;
  wordcloud_positive: WordCloudItem[];
  wordcloud_negative: WordCloudItem[];
  high_value_comments: HighValueComment[];
}

// -----------------------------
// API wrappers
// Base prefix: /api/comments
// -----------------------------

export async function getProvinces() {
  const { data } = await http.get<ProvinceOut[]>("/api/comments/provinces");
  return data;
}

export async function getCities(params?: { province?: string }) {
  const { data } = await http.get<CityOut[]>("/api/comments/cities", { params });
  return data;
}

export type SightSort = "heat_desc" | "score_desc" | "comment_desc";

export async function getSights(params?: {
  province?: string;
  city_id?: string;
  keyword?: string;
  sort?: SightSort;
  limit?: number;
}) {
  const { data } = await http.get<SightListItemOut[]>("/api/comments/sights", { params });
  return data;
}

export async function getSightDetail(sightId: number) {
  const { data } = await http.get<SightDetailOut>(`/api/comments/sights/${sightId}`);
  return data;
}

export type CommentSort = "date_desc" | "date_asc" | "score_desc" | "score_asc";

export async function getSightComments(params: {
  sightId: number; // keep existing name for compatibility
  ctripId?: number; // preferred: pass detail.ctrip_id here
  page?: number;
  page_size?: number;
  sort?: CommentSort;
}) {
  const { sightId, ctripId, ...rest } = params;
  const realId = typeof ctripId === "number" ? ctripId : sightId;
  const { data } = await http.get<CommentPageOut>(`/api/comments/sights/${realId}/comments`, {
    params: rest,
  });
  return data;
}

export async function fetchSightComments(
  sightId: number,
  payload?: FetchCommentsIn,
  ctripId?: number
) {
  const realId = typeof ctripId === "number" ? ctripId : sightId;
  const { data } = await http.post<FetchCommentsOut>(
    `/api/comments/sights/${realId}/fetch-comments`,
    payload ?? {}
  );
  return data;
}

export async function analyzeSightComments(sightId: number, payload?: AnalyzeIn, ctripId?: number) {
  const realId = typeof ctripId === "number" ? ctripId : sightId;
  const { data } = await http.post<AnalyzeOut>(
    `/api/comments/sights/${realId}/analyze`,
    payload ?? {}
  );
  return data;
}

// -----------------------------
// Crawl job (spider progress)
// -----------------------------

export interface CrawlRunIn {
  latest?: boolean; // default false
  headless?: boolean; // default true
}

export interface CrawlStartOut {
  job_id: string;
  status: string; // running
}

export interface CrawlStatusOut {
  job_id: string;
  status: "running" | "success" | "failed";
  sight_id: number;
  city_id: string;
  latest: boolean;
  headless: boolean;
  latest_line: string;
  started_at: string;
  finished_at?: string | null;
  return_code?: number | null;
  error?: string | null;
}

// Export analysis result json (download)
// Tip: use window.open(exportAnalysis(sightId, detail.ctrip_id), "_blank")
export function exportAnalysis(sightId: number, ctripId?: number) {
  const realId = typeof ctripId === "number" ? ctripId : sightId;
  const base = (http.defaults.baseURL ?? "").replace(/\/$/, "");
  return `${base}/api/comments/sights/${realId}/analysis/export`;
}

// Start spider crawl as background job
export async function startCrawlJob(
  sightId: number,
  payload?: CrawlRunIn,
  ctripId?: number
) {
  const realId = typeof ctripId === "number" ? ctripId : sightId;
  const { data } = await http.post<CrawlStartOut>(
    `/api/comments/sights/${realId}/crawl`,
    payload ?? { latest: false, headless: true }
  );
  return data;
}

// Poll crawl job status (for UI progress)
export async function getCrawlJobStatus(jobId: string) {
  const { data } = await http.get<CrawlStatusOut>(`/api/comments/crawl-jobs/${jobId}`);
  return data;
}

export default {
  getProvinces,
  getCities,
  getSights,
  getSightDetail,
  getSightComments,
  fetchSightComments,
  analyzeSightComments,
  startCrawlJob,
  getCrawlJobStatus,
  exportAnalysis,
};

