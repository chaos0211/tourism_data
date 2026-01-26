import http from "./http";
import type { SelectOption } from "./analytics";

export interface SpiderRunRequest {
  city: string;
  pages?: number;
  start_page?: number;
}

export interface SpiderRunResponse {
  status: string;
  message: string;
  pid?: number;
}

export interface CtripSightDTO {
  id: number;
  city_id: string;
  city_name: string;
  province?: string;
  url?: string;
  ctrip_id: number;
  name: string;
  address?: string;
  score: number;
  ranking_text?: string;
  price?: string;
  location?: string;
  description?: string;
  cover_image_urls?: string;
  comment_count_all: number;
  comment_count_good: number;
  comment_count_after_buy: number;
  comment_count_bad: number;
  heat_score: number;
  created_at?: string;
  updated_at?: string;
}

export interface CtripSightPage {
  total: number;
  items: CtripSightDTO[];
  page: number;
  size: number;
}

export interface CityFilterItemOut {
  city_id: string;
  city_name: string;
  province?: string;
}

export async function runSpider(data: SpiderRunRequest): Promise<SpiderRunResponse> {
  const { data: res } = await http.post<SpiderRunResponse>("/spider/run", data);
  return res;
}

export async function listSights(params: {
  page: number;
  size: number;
  province?: string;
  city_name?: string;
}): Promise<CtripSightPage> {
  const { data } = await http.get<CtripSightPage>("/spider/sights", { params });
  return data;
}

export async function fetchSpiderProvinces(): Promise<string[]> {
  // 爬虫管理页省份下拉：从 comments 模块读取（数据来自 cities 表）
  const { data } = await http.get<Array<{ name: string }>>("/api/comments/provinces");
  // 后端返回 [{ name: "湖北" }, ...]，前端下拉只需要 string[]
  return (data || []).map((x) => x?.name).filter(Boolean) as string[];
}

export async function fetchSpiderCities(province?: string): Promise<CityFilterItemOut[]> {
  // 爬虫管理页城市下拉：从 comments 模块读取（数据来自 cities 表）
  const { data } = await http.get<Array<{ city_id: string; city_name: string; province?: string }>>("/api/comments/cities", {
    params: { province: province || undefined },
  });

  // 统一适配为 CityFilterItemOut
  return (data || []).map((x) => ({
    city_id: x.city_id,
    city_name: x.city_name,
    province: x.province,
  }));
}

export default {
  runSpider,
  listSights,
  fetchSpiderProvinces,
  fetchSpiderCities,
};
