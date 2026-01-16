# etl/verify_proxies.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import argparse
import time
import ssl
import http.client
from urllib.parse import urlparse

from proxy_pool_client import ProxyPoolClient


# 用一个稳定的「详情页」做严格校验：必须能完成 HTTPS/CONNECT + 返回的 HTML 命中“详情页结构特征”
# 注意：不要强依赖固定中文景点名（有些页面会 A/B、动态渲染、或不同地区返回不同文案）
TEST_URL = "https://you.ctrip.com/sight/xian7/1444.html?scene=online"

# 详情页结构特征：命中这些标记才认为“像真的详情页”（否则很可能是空页/跳转/风控/注水页）
REQUIRED_MARKERS = [
    "titleView",         # 详情页标题区域
    "<h1",              # 景点名一般在 h1
    "you.ctrip.com/sight"  # 页面基本路径特征
]

# 识别携程风控/安全验证页面的关键词（命中则直接判 BAD）
SECURITY_KEYWORDS = [
    # 中文典型风控词
    "安全验证",
    "访问受限",
    "请输入验证码",
    "滑动验证",
    "人机验证",
    "行为验证",
    # 第三方/前端风控组件特征
    "geetest",
    "极验",
    "captcha",
    "recaptcha",
    "hcaptcha",
]

# 一些常见 socks 端口（这类代理喂给 Chrome 的 --proxy-server=http:// 会导致“隧道失败/秒退/崩溃”）
SOCKS_LIKE_PORTS = {1080, 10808, 10809, 9050, 9051, 9075}


def _looks_like_socks(proxy: str) -> bool:
    try:
        port = int(proxy.rsplit(":", 1)[-1])
        return port in SOCKS_LIKE_PORTS
    except Exception:
        return False


def _is_security_page(html_head: str) -> bool:
    low = (html_head or "").lower()
    return any((k or "").lower() in low for k in SECURITY_KEYWORDS)


def _hit_required_markers(html_head: str) -> bool:
    low = (html_head or "").lower()
    return all((m or "").lower() in low for m in REQUIRED_MARKERS)


def quick_check(proxy: str, timeout: int = 12) -> tuple[bool, str, bool]:
    """严格校验代理是否“对携程景点详情页可用”。

    返回 (ok, reason, force_delete)
    - ok=True：必须满足：HTTPS/CONNECT 可用 + TLS 可握手 + GET 返回的 HTML 命中“详情页结构特征”（REQUIRED_MARKERS）
    - force_delete=True：CONNECT 失败/不支持/命中安全验证页/疑似 socks 代理（对 Chrome 非法） -> 应立即从池里删除

    说明：不用 requests；用标准库 http.client 走真实 CONNECT 隧道。
    """
    p = (proxy or "").strip()
    if not p:
        return False, "EMPTY_PROXY", False

    # socks 端口直接判坏：喂给 Chrome 会导致 ERR_TUNNEL/秒关/子进程崩溃
    if _looks_like_socks(p):
        return False, "SOCKS_LIKE_PORT", True

    # 解析目标 URL
    u = urlparse(TEST_URL)
    dest_host = u.hostname or "you.ctrip.com"
    dest_port = 443
    path = u.path or "/"
    if u.query:
        path = path + "?" + u.query

    # 解析代理
    try:
        phost, pport_s = p.rsplit(":", 1)
        pport = int(pport_s)
    except Exception:
        return False, "BAD_PROXY_FORMAT", True

    # 用代理作为连接端点，通过 set_tunnel 建立到 dest_host:443 的 CONNECT
    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(phost, pport, timeout=timeout, context=ctx)
    conn.set_tunnel(dest_host, dest_port)

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "identity",
        "Connection": "close",
        "Host": dest_host,
    }

    try:
        # 发起 GET（内部会：连接到代理 -> CONNECT -> TLS 握手 -> GET）
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()

        status = int(getattr(resp, "status", 0) or 0)

        # 明确判坏：这类状态码对 Chrome/UC 基本不可用，且多为代理本身/认证/风控
        if status in (400, 401, 403, 407, 408, 429, 451):
            return False, f"HTTP_{status}", True

        if status >= 500:
            return False, f"HTTP_{status}", False

        # 只读取一部分，足够判断
        raw = resp.read(30000) or b""
        try:
            head = raw.decode("utf-8")
        except Exception:
            head = raw.decode("gb18030", errors="ignore")

        # 风控页：直接删
        if _is_security_page(head):
            return False, f"SECURITY_{status}", True

        # 必须命中详情页结构特征（比固定中文名更稳）
        if not _hit_required_markers(head):
            # 这类不一定要删：可能是弱代理返回空白/跳转/注水页，也可能是目标页渲染差异
            return False, f"MISS_MARKERS_{status}", False

        return True, f"OK_{status}", False

    except TimeoutError:
        return False, "TIMEOUT", False
    except ssl.SSLError:
        return False, "TLS_FAIL", True
    except OSError as e:
        # 典型：Connection reset / Broken pipe / No route / tunnel fail
        msg = (str(e) or "").lower()
        if "reset" in msg or "broken" in msg or "refused" in msg:
            return False, "CONNECT_OR_RESET", True
        return False, f"OSERR_{type(e).__name__}", True
    except Exception as e:
        return False, f"EXC_{type(e).__name__}", True
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="测试多少个代理（默认30）")
    ap.add_argument("--sleep", type=float, default=0.3, help="每次测试间隔")
    ap.add_argument("--timeout", type=int, default=12, help="单次请求超时")
    ap.add_argument("--delete-bad", action="store_true", help="坏代理直接从池里 delete")
    ap.add_argument("--golden", type=int, default=10, help="挑选前 N 个黄金代理（默认10）")
    ap.add_argument("--golden-out", type=str, default="", help="将黄金代理输出到文件（一行一个 ip:port）")
    args = ap.parse_args()

    pool = ProxyPoolClient()
    ok_list = []
    bad_list = []

    for i in range(1, args.n + 1):
        p = pool.get()
        if not p:
            print(f"[{i}/{args.n}] no proxy from pool")
            time.sleep(args.sleep)
            continue

        ok, reason, force_delete = quick_check(p, timeout=args.timeout)
        if ok:
            ok_list.append((p, reason))
            print(f"[{i}/{args.n}] ✅ {p} {reason}")
        else:
            bad_list.append((p, reason))
            print(f"[{i}/{args.n}] ❌ {p} {reason}")
            # 命中安全验证页：无条件删除（更严格）
            if force_delete or args.delete_bad:
                pool.delete(p)

        time.sleep(args.sleep)

    print("\n=== SUMMARY ===")
    print(f"OK={len(ok_list)}  BAD={len(bad_list)}")
    if ok_list:
        print("Top OK proxies:")
        for p, reason in ok_list[:10]:
            print(f"  {p} {reason}")


    # 输出黄金代理：供主爬虫启动前“预热”筛选（建议 5-10 个）
    golden = [p for p, _ in ok_list[: max(0, args.golden)]]
    print("\n=== GOLDEN PROXIES ===")
    if not golden:
        print("(empty)")
    else:
        for p in golden:
            print(p)

    if args.golden_out and golden:
        with open(args.golden_out, "w", encoding="utf-8") as f:
            for p in golden:
                f.write(p + "\n")
        print(f"[OUT] wrote golden proxies -> {args.golden_out}")


if __name__ == "__main__":
    main()