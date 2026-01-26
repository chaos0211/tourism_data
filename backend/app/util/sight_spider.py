

"""携程景点详情页（Doc HTML）字段解析 Demo

目标：从详情页 Doc 中解析：
1) address 地址
2) description 介绍（先留空）
3) comment_count_* 评论数量（全部/好评/消费后评价/差评）
4) cover_image_urls 封面图片列表（优先缩略图 D_256_180）

示例页面：
https://you.ctrip.com/sight/shaoxing18/2193.html?scene=online

运行：
python sight_spider.py

备注：携程反爬较强，如果触发验证码/风控页，需要更新 Cookie 或降低频率。
"""

import json
import os
import random
import re
import time
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

import requests
from lxml import etree


@dataclass
class SightDetail:
    url: str
    address: str = ""
    description: str = ""  # 先留空：目前 Doc 中未发现
    comment_count_all: int = 0
    comment_count_good: int = 0
    comment_count_after_buy: int = 0
    comment_count_bad: int = 0
    cover_image_urls: List[str] = None


class CtripSightDetailSpider:
    BASE = "https://you.ctrip.com"

    def __init__(
        self,
        timeout: int = 15,
        min_delay: float = 0.8,
        max_delay: float = 1.6,
        cookie: Optional[str] = None,
    ):
        self.timeout = timeout
        self.min_delay = min_delay
        self.max_delay = max_delay

        self.session = requests.Session()
        self.headers = self._build_headers(cookie=cookie)

    def _build_headers(self, cookie: Optional[str] = None) -> Dict[str, str]:
        # 强烈建议：从浏览器 Copy as cURL 获取 headers/cookie
        headers = {
            "authority": "you.ctrip.com",
            "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "accept-language": "zh-CN,zh;q=0.9",
            "cache-control": "no-cache",
            "pragma": "no-cache",
            "upgrade-insecure-requests": "1",
            "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "referer": f"{self.BASE}/sight/shaoxing18.html",
            "Cookie": "GUID=09031166118761420759; _RSG=2FaJY9neKt0V4Krr2BV2I8; _RDG=28629416c7968b29e714fe9c07ac328f38; _RGUID=0dd4a312-624e-43c2-8482-7cb0b5d5411f; _bfaStatusPVSend=1; UBT_VID=1742191700447.45u3j4; _abtest_userid=e8c5aa71-391b-46ef-ba71-eb2fc6d230c6; MKT_CKID=1752763014049.9hfi6.lqwr; _ga=GA1.1.1664875116.1752814289; FlightIntl=Search=[%22SZX|%E6%B7%B1%E5%9C%B3(SZX)|30|SZX|480%22%2C%22WUH|%E6%AD%A6%E6%B1%89(WUH)|477|WUH|480%22%2C%222025-07-18%22]; _RF1=240e%3A36c%3Ad7c%3Aab02%3A28b8%3Ae353%3A71b0%3A69a7; nfes_isSupportWebP=1; nfes_isSupportWebP=1; _gcl_aw=GCL.1765527238.EAIaIQobChMI2uyxus23kQMVyeUWBR3KGia1EAAYAyAAEgI2WfD_BwE; ibulocale=zh_cn; cookiePricesDisplayed=CNY; _ga_9BZF483VNQ=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; _ga_5DVRDQD429=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h451998141; _ga_B77BES1Z8Z=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; Hm_lvt_a8d6737197d542432f4ff4abc6e06384=1766091298,1766369170,1766408983,1766441838; ibulanguage=CN; HMACCOUNT=BC3B99FF8DD76623; ASP.NET_SessionSvc=MTAuMTEyLjk5Ljg0fDkwOTB8b3V5YW5nfGRlZmF1bHR8MTc1Mzk1MjIxNDcyOQ; Hm_lvt_e4211314613fcf074540918eb10eeecb=1766687275,1766822017,1767214865; Hm_lpvt_e4211314613fcf074540918eb10eeecb=1769094457; _ubtstatus=%7B%22vid%22%3A%221742191700447.45u3j4%22%2C%22sid%22%3A124%2C%22pvid%22%3A7%2C%22pid%22%3A600001375%7D; _bfi=p1%3D600001375%26p2%3D103045%26v1%3D7%26v2%3D1; _bfaStatus=success; _pd=%7B%22_o%22%3A32%2C%22s%22%3A1054%2C%22_s%22%3A4%7D; _bfa=1.1742191700447.45u3j4.1.1769102435342.1769103366005.126.16.290510; _jzqco=%7C%7C%7C%7C%7C1.1009264209.1752763014028.1769102436564.1769103366460.1769102436564.1769103366460.0.0.0.644.644"
        }

        # 你可以通过环境变量注入 cookie：
        # export CTRIP_COOKIE='xxx'
        env_cookie = os.environ.get("CTRIP_COOKIE")

        if cookie:
            headers["cookie"] = cookie
        elif env_cookie:
            headers["cookie"] = env_cookie
        else:
            # 如果你本地之前抓列表页能跑通，把当时的 cookie 粘贴到这里
            headers["cookie"] = ""

        return headers

    def _sleep(self) -> None:
        time.sleep(random.uniform(self.min_delay, self.max_delay))

    def fetch_html(self, url: str) -> str:
        resp = self.session.get(url, headers=self.headers, timeout=self.timeout)
        resp.raise_for_status()
        html = resp.text

        # 基础风控识别（命中就抛错）
        risk_keywords = ["验证码", "安全验证", "访问受限", "系统检测到"]
        if any(k in html for k in risk_keywords):
            raise RuntimeError(
                "疑似触发携程风控/验证码页面。建议：更新 Cookie、降低频率、或改用浏览器自动化。"
            )

        return html

    @staticmethod
    def _safe_first(lst: List[str], default: str = "") -> str:
        return lst[0].strip() if lst else default

    @staticmethod
    def _to_int(text: str, default: int = 0) -> int:
        """从文本中提取数字：'全部( 7729 )' / '(2386)' / '\n7729\n'"""
        if not text:
            return default
        digits = "".join([c for c in text if c.isdigit()])
        return int(digits) if digits else default

    @staticmethod
    def _extract_urls_from_style(style_list: List[str]) -> List[str]:
        """从 style='background-image:url(XXX)' 中提取图片链接"""
        urls: List[str] = []
        for s in style_list:
            if not s:
                continue
            # 兼容 url("...") / url('...') / url(...)
            m = re.search(r"url\((.*?)\)", s, flags=re.IGNORECASE)
            if not m:
                continue
            u = m.group(1).strip().strip('"').strip("'")
            if u and u not in urls:
                urls.append(u)
        return urls

    def parse_detail(self, html: str, url: str) -> SightDetail:
        tree = etree.HTML(html)

        # 1) address
        address = self._safe_first(
            tree.xpath(
                '//div[contains(@class,"baseInfoContent")]//p[contains(@class,"baseInfoText")]/text()'
            ),
            default="",
        )
        # 2) description 介绍（把 p 内部所有文本（含 span）拼成一整段）
        desc_ps = tree.xpath(
            '//div[contains(@class,"moduleContent")]'
            '//div[contains(@class,"LimitHeightText")]'
            '//p'
        )
        if desc_ps:
            # 等价于 XPath string(.): 获取 p 节点内全部文本（包含 span 内文字）
            raw_desc = "".join(desc_ps[0].xpath('.//text()'))
            # 清理多余空白/换行
            description = re.sub(r"\s+", " ", raw_desc).strip()
        else:
            description = ""

        # 3) 评论数量
        # 目标：<div class="hotTags"> <span class="hotTag">全部(7729)</span> ...
        # 注意：lxml 不支持在节点选择后直接用 /string(.)，需要先拿到元素再 string(.)
        tag_spans = tree.xpath('//div[contains(@class,"hotTags")]//span[contains(@class,"hotTag")]')
        tag_texts: List[str] = []
        for sp in tag_spans:
            # 等价于 XPath string(.)，把 span 内部的所有文本拼起来
            tag_texts.append("".join(sp.xpath('.//text()')))

        counts = {
            "all": 0,
            "good": 0,
            "after_buy": 0,
            "bad": 0,
        }

        for t in tag_texts:
            # 去掉所有空白和换行
            t_clean = "".join(t.split())
            if not t_clean:
                continue

            if "全部" in t_clean:
                counts["all"] = self._to_int(t_clean)
            elif "好评" in t_clean:
                counts["good"] = self._to_int(t_clean)
            elif "消费后评价" in t_clean:
                counts["after_buy"] = self._to_int(t_clean)
            elif "差评" in t_clean:
                counts["bad"] = self._to_int(t_clean)

        # 4) 封面图 cover_image_urls（优先缩略图 swiperThumbnailItem）
        thumb_styles = tree.xpath(
            '//div[contains(@class,"baseInfoModule")]//div[contains(@class,"swiperThumbnail")]'
            '//div[contains(@class,"swiperThumbnailItem")]/@style'
        )

        main_styles = tree.xpath(
            '//div[contains(@class,"baseInfoModule")]//div[contains(@class,"swiperMain")]'
            '//div[contains(@class,"swiperItem")]/@style'
        )

        cover_image_urls = self._extract_urls_from_style(thumb_styles)
        if not cover_image_urls:
            cover_image_urls = self._extract_urls_from_style(main_styles)

        return SightDetail(
            url=url,
            address=address,
            description=description,
            comment_count_all=counts["all"],
            comment_count_good=counts["good"],
            comment_count_after_buy=counts["after_buy"],
            comment_count_bad=counts["bad"],
            cover_image_urls=cover_image_urls,
        )

    def crawl_one(self, url: str) -> SightDetail:
        html = self.fetch_html(url)
        self._sleep()
        return self.parse_detail(html, url=url)


if __name__ == "__main__":
    target_url = "https://you.ctrip.com/sight/shaoxing18/2193.html?scene=online"

    spider = CtripSightDetailSpider(
        timeout=15,
        min_delay=0.8,
        max_delay=1.6,
        cookie=None,  # 也可以直接传 cookie 字符串
    )

    detail = spider.crawl_one(target_url)

    # 输出结果
    print(json.dumps(asdict(detail), ensure_ascii=False, indent=2))

    # 简单断言：如果你期待固定值，可以临时打开这些校验
    # assert detail.address == "绍兴市越城区鲁迅中路241号"
    # assert detail.comment_count_all == 7729