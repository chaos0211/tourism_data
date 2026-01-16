import json
import os
import re
import socket
import time
from contextlib import suppress

import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, WebDriverException

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/109.0.0.0 Safari/537.36"
POOL_URL = os.environ.get("POOL", "http://127.0.0.1:5010/get/")
PROXY_TRIES = int(os.environ.get("PROXY_TRIES", "10"))
HEADLESS = os.environ.get("HEADLESS", "0") == "1"
MAX_DRIVER_RESTARTS = int(os.environ.get("MAX_DRIVER_RESTARTS", "10"))

# HTTPS/CONNECT 预检目标：只要代理能为该域建立 443 隧道即可
TUNNEL_HOST = os.environ.get("TUNNEL_HOST", "you.ctrip.com")
TUNNEL_PORT = int(os.environ.get("TUNNEL_PORT", "443"))

CONNECT_TIMEOUT = float(os.environ.get("CONNECT_TIMEOUT", "4"))
# 最多从池里拉多少次做预检（有时候 100 个里才出 1 个可用）
POOL_FETCH_MAX = int(os.environ.get("POOL_FETCH_MAX", "500"))
# 连续空池多少次后才放弃（避免 /get 一直空导致死等）
POOL_EMPTY_MAX = int(os.environ.get("POOL_EMPTY_MAX", "200"))


def _parse_proxy(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    with suppress(Exception):
        obj = json.loads(t)
        if isinstance(obj, dict):
            p = str(obj.get("proxy", "") or "").strip()
            p = re.sub(r"^https?://", "", p, flags=re.I)
            if p:
                return p
    m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", t)
    return m.group(1) if m else ""


def get_proxy_from_pool(timeout: float = 6.0) -> str:
    # 兼容你 curl 看到的 /get 会 302 到 /get/
    for u in (POOL_URL, POOL_URL.rstrip("/") + "/"):
        try:
            r = requests.get(u, timeout=timeout, allow_redirects=True)
            if r.status_code != 200:
                continue
            p = _parse_proxy(r.text)
            if p:
                return p
        except Exception:
            continue
    return ""


def _connect_precheck(proxy: str, host: str = TUNNEL_HOST, port: int = TUNNEL_PORT, timeout: float = CONNECT_TIMEOUT) -> tuple[bool, str]:
    """返回 (ok, reason)。只做 HTTP CONNECT 的第一段握手，不做 TLS 握手。"""
    try:
        ip, p = proxy.split(":", 1)
        p = int(p)
    except Exception:
        return False, "BAD_PROXY_FORMAT"

    req = (
        f"CONNECT {host}:{port} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Proxy-Connection: keep-alive\r\n"
        "Connection: keep-alive\r\n"
        "User-Agent: Chrome\r\n"
        "\r\n"
    ).encode("utf-8", "ignore")

    s = None
    try:
        s = socket.create_connection((ip, p), timeout=timeout)
        s.settimeout(timeout)
        s.sendall(req)
        data = b""
        # 读取到 header 结束（\r\n\r\n）或最多 8KB
        while b"\r\n\r\n" not in data and len(data) < 8192:
            chunk = s.recv(1024)
            if not chunk:
                break
            data += chunk
        head = data.decode("iso-8859-1", "ignore")
        first = head.split("\r\n", 1)[0].strip()
        # 典型：HTTP/1.1 200 Connection Established
        if " 200 " in first or first.endswith(" 200"):
            return True, first
        return False, f"CONNECT_BAD_{first or 'NO_RESP'}"
    except Exception as e:
        return False, f"CONNECT_EXC_{type(e).__name__}"
    finally:
        with suppress(Exception):
            if s:
                s.close()


def main():
    # warmup 链路：先主站再 you 子站，再进一个详情页触发更多 cookie
    home1 = os.environ.get("HOME1", "https://www.ctrip.com/")
    home2 = os.environ.get("HOME2", "https://you.ctrip.com/")
    detail = os.environ.get(
        "DETAIL",
        "https://you.ctrip.com/sight/beijing1/143296.html?scene=online",
    )
    timeout = float(os.environ.get("TIMEOUT", "12"))

    def build_options(proxy: str | None) -> Options:
        opt = Options()
        opt.add_argument(f"--user-agent={UA}")
        # 这几个在 macOS + 代理场景下更稳，避免渲染/沙箱导致的闪退
        opt.add_argument("--no-sandbox")
        opt.add_argument("--disable-dev-shm-usage")
        opt.add_argument("--disable-gpu")
        opt.add_argument("--disable-background-networking")
        opt.add_argument("--disable-background-timer-throttling")
        opt.add_argument("--disable-renderer-backgrounding")
        opt.add_argument("--disable-quic")
        opt.add_argument("--ignore-certificate-errors")
        opt.add_argument("--window-size=1280,900")
        opt.add_argument("--disable-blink-features=AutomationControlled")
        if HEADLESS:
            opt.add_argument("--headless=new")

        # DOMReady 就放行，避免代理下资源加载卡死
        opt.set_capability("pageLoadStrategy", "eager")

        # 关闭图片/字体减少负载
        prefs = {
            "profile.managed_default_content_settings.images": 2,
            "profile.managed_default_content_settings.fonts": 2,
            "profile.default_content_setting_values.notifications": 2,
        }
        opt.add_experimental_option("prefs", prefs)

        if not proxy:
            raise RuntimeError("proxy is required for this run")
        opt.add_argument(f"--proxy-server=http://{proxy}")
        opt.add_argument("--proxy-bypass-list=<-loopback>")
        return opt

    def start_driver(proxy: str | None):
        print(f"[INFO] starting chrome with PROXY={proxy} (tunnel_target={TUNNEL_HOST}:{TUNNEL_PORT})")
        d = webdriver.Chrome(options=build_options(proxy))
        d.set_page_load_timeout(timeout)
        # 快速探测 driver 是否立刻崩（如果崩，execute_script 会抛异常）
        d.execute_script("return 1")
        return d

    # 生成候选代理：必须先通过 HTTPS/CONNECT 预检
    candidates: list[str | None] = []
    got = 0
    empty_count = 0
    checked = 0

    # 统计一下常见失败原因，便于你判断池子质量（不影响流程）
    bad_reason_cnt: dict[str, int] = {}

    # 最多拉 POOL_FETCH_MAX 次，直到拿到 PROXY_TRIES 个可用代理
    for i in range(1, POOL_FETCH_MAX + 1):
        p = get_proxy_from_pool(timeout=6.0)
        if not p:
            empty_count += 1
            print(f"[POOL] empty ({empty_count}/{POOL_EMPTY_MAX}) -> sleep")
            time.sleep(1.0)
            if empty_count >= POOL_EMPTY_MAX:
                print("[POOL] too many empty responses -> stop fetching")
                break
            continue

        empty_count = 0
        checked += 1

        ok, reason = _connect_precheck(p)
        if not ok:
            bad_reason_cnt[reason] = bad_reason_cnt.get(reason, 0) + 1
            # 控制台别刷太多：仍然打印，但带上进度
            print(f"[BAD] ({checked}/{POOL_FETCH_MAX}) proxy={p} tunnel_precheck={reason} -> skip")
            continue

        print(f"[OK] ({checked}/{POOL_FETCH_MAX}) proxy={p} tunnel={reason}")
        candidates.append(p)
        got += 1
        if got >= PROXY_TRIES:
            break

    if not candidates:
        # 没有任何可用 https tunnel 的代理，就不启动 Chrome（避免误判）
        top_bad = sorted(bad_reason_cnt.items(), key=lambda x: x[1], reverse=True)[:5]
        print(f"[DIAG] checked={checked} empty_runs={empty_count} top_bad={top_bad}")
        raise RuntimeError("no usable proxy after CONNECT precheck; pool quality too low (increase POOL_FETCH_MAX or fix pool)")

    driver = None
    last_start_err = None
    # 最多重启 MAX_DRIVER_RESTARTS 次（避免无限循环）
    for idx, p in enumerate(candidates[:MAX_DRIVER_RESTARTS], start=1):
        try:
            driver = start_driver(p)
            proxy = p or "DIRECT"
            break
        except Exception as e:
            last_start_err = e
            print(f"[WARN] chrome start failed ({idx}/{MAX_DRIVER_RESTARTS}) proxy={p or 'DIRECT'} err={type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}")
            with suppress(Exception):
                if driver:
                    driver.quit()
            driver = None
            continue

    if driver is None:
        raise RuntimeError(f"chrome start failed after retries: {type(last_start_err).__name__ if last_start_err else 'unknown'}")

    try:
        print(f"[INFO] using proxy = {proxy}")

        def dump(tag: str):
            cookies = driver.get_cookies()
            print(f"[INFO] {tag} cookies count = {len(cookies)}")
            for c in cookies:
                print(
                    f"[COOKIE] {c.get('name')} = {c.get('value')} "
                    f"domain={c.get('domain')} path={c.get('path')}"
                )

            # 当前页面 document.cookie（只包含当前 domain 下可读 cookie）
            doc_cookie = ""
            try:
                doc_cookie = driver.execute_script("return document.cookie") or ""
            except Exception:
                doc_cookie = ""
            print(f"[DOC_COOKIE] {doc_cookie}")

            # 拼成 Header 风格（按 name 去重，后写覆盖前写）
            merged = {}
            for c in cookies:
                n = c.get("name")
                v = c.get("value")
                if n is None or v is None:
                    continue
                merged[str(n)] = str(v)
            header = "; ".join([f"{k}={v}" for k, v in merged.items()])
            print(f"[COOKIE_HEADER] {header}")

        def safe_get(u: str):
            print(f"[INFO] opening {u}")
            try:
                driver.get(u)
                return True
            except TimeoutException:
                print(f"[WARN] page load timeout -> window.stop() url={u}")
                with suppress(Exception):
                    driver.execute_script("window.stop();")
                return False
            except WebDriverException as e:
                print(f"[WARN] webdriver error on get url={u} err={str(e).splitlines()[0] if str(e) else type(e).__name__}")
                with suppress(Exception):
                    driver.execute_script("window.stop();")
                return False

        # 先访问 you 子站（更轻，更容易下发 cookie）
        safe_get(home2)
        time.sleep(2.0)

        # 轻微滚动触发埋点/二次请求
        with suppress(Exception):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
        time.sleep(1.5)

        # 再尝试主站（可能在代理下卡死，但不影响我们验证 cookie）
        safe_get(home1)
        time.sleep(2.0)

        with suppress(Exception):
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
        time.sleep(1.5)

        # 暂不访问景点页：先确认在代理/直连下能否稳定拿到首页 cookie
        title = driver.title
        print(f"[INFO] page title = {title}")

        dump("AFTER_HOME2")

        if not driver.get_cookies():
            print("[WARN] no cookies collected ❌")
        else:
            print("[OK] warmup cookie collection SUCCESS ✅")

        input("按回车键退出浏览器...")

    finally:
        with suppress(Exception):
            if driver:
                driver.quit()


if __name__ == "__main__":
    main()