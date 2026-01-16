# etl/test_spider.py
# -*- coding: utf-8 -*-
"""自包含代理池验证脚本（selenium + proxy_pool 本机API，不入库）

做什么：
- 直接请求本机 proxy_pool：GET http://127.0.0.1:5010/get/ 拿到一个 proxy
- 本文件内完成代理筛选：
  - socks-like 端口跳过
  - HTTPS/CONNECT 预检（CONNECT you.ctrip.com:443 必须返回 200）
- 通过筛选后才启动 Selenium Chrome，并设置 --proxy-server
- warmup 打开 https://you.ctrip.com/ 自动生成 cookie
- 打开目标景点页 URL 抓 name（XPath）
- 最多尝试 10 个代理；成功打印结果并 exit(0)，否则 exit(1)

用法：
  python etl/test_spider.py

环境变量：
  POOL=http://127.0.0.1:5010/get/          # proxy_pool get 接口（注意尾部 /）
  URL=https://you.ctrip.com/sight/...      # 目标页
  TIMEOUT=12                               # selenium page_load_timeout + 等待元素
  TRIES=10                                 # 尝试代理数量
  HEADLESS=0/1                             # 是否无头
  DELETE_BAD=0/1                           # 是否在 CONNECT 失败时尝试调用 delete 接口（默认不删）
"""

import json
import os
import re
import socket
import sys
import time
from contextlib import suppress

import requests
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service

POOL_URL = os.environ.get("POOL", "http://127.0.0.1:5010/get/")
URL = os.environ.get(
    "URL",
    "https://you.ctrip.com/sight/beijing1/143296.html?scene=online",
)
TIMEOUT_SEC = float(os.environ.get("TIMEOUT", "12"))
TRIES = int(os.environ.get("TRIES", "10"))
HEADLESS = os.environ.get("HEADLESS", "0") == "1"
DELETE_BAD = os.environ.get("DELETE_BAD", "0") == "1"

# 景点 name 的 XPath
XPATH_NAME = '//div[@class="titleView"]/div[@class="title"]/h1'

# 常见 socks 端口：这类代理用 http proxy 喂给 Chrome 往往直接 tunnel fail 或秒关
SOCKS_LIKE_PORTS = {1080, 10808, 10809, 9050, 9051, 9075}


def _parse_proxy(text: str) -> str:
    """兼容两种返回：JSON {"proxy":"ip:port"} 或直接文本 ip:port。"""
    t = (text or "").strip()
    if not t:
        return ""

    # 先 JSON
    with suppress(Exception):
        obj = json.loads(t)
        if isinstance(obj, dict):
            p = str(obj.get("proxy", "") or "").strip()
            p = re.sub(r"^https?://", "", p, flags=re.I)
            if p:
                return p

    # 兜底从文本抓
    m = re.search(r"(\d+\.\d+\.\d+\.\d+:\d+)", t)
    return m.group(1) if m else ""


def looks_like_socks(proxy: str) -> bool:
    try:
        port = int(proxy.rsplit(":", 1)[-1])
        return port in SOCKS_LIKE_PORTS
    except Exception:
        return False


def get_proxy_from_pool(timeout: float = 6.0) -> str:
    """从本机 proxy_pool 取一个代理。"""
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


def try_delete_proxy(proxy: str) -> None:
    """尽最大可能调用 proxy_pool 删除接口（不同版本路径不一致，所以做多种尝试）。"""
    if not DELETE_BAD:
        return

    candidates = []
    base = POOL_URL
    # 常见 delete：/delete/?proxy=ip:port
    # 或 /delete/<ip:port>
    with suppress(Exception):
        if base.endswith("/get/"):
            candidates.append(base.replace("/get/", "/delete/?proxy=" + proxy))
            candidates.append(base.replace("/get/", "/delete/" + proxy))
        if base.endswith("/get"):
            candidates.append(base.replace("/get", "/delete/?proxy=" + proxy))
            candidates.append(base.replace("/get", "/delete/" + proxy))

    # 再补一个基于 host 的拼法
    with suppress(Exception):
        m = re.match(r"^(https?://[^/]+)", base)
        if m:
            host = m.group(1)
            candidates.append(f"{host}/delete/?proxy={proxy}")
            candidates.append(f"{host}/delete/{proxy}")

    seen = set()
    for url in candidates:
        if not url or url in seen:
            continue
        seen.add(url)
        with suppress(Exception):
            requests.get(url, timeout=4.0, allow_redirects=True)


def connect_precheck_http_tunnel(
    proxy: str,
    host: str = "you.ctrip.com",
    port: int = 443,
    timeout: float = 6.0,
) -> tuple[bool, str]:
    """HTTPS/CONNECT 预检：CONNECT 不是 200 就直接判 BAD。"""
    try:
        phost, pport_s = proxy.rsplit(":", 1)
        pport = int(pport_s)
    except Exception:
        return False, "BAD_PROXY_FORMAT"

    s = None
    try:
        s = socket.create_connection((phost, pport), timeout=timeout)
        s.settimeout(timeout)
        req = (
            f"CONNECT {host}:{port} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Proxy-Connection: keep-alive\r\n"
            "Connection: keep-alive\r\n"
            "User-Agent: Mozilla/5.0\r\n"
            "\r\n"
        ).encode("utf-8")
        s.sendall(req)

        data = b""
        while b"\r\n\r\n" not in data and len(data) < 8192:
            chunk = s.recv(1024)
            if not chunk:
                break
            data += chunk

        first = data.split(b"\r\n", 1)[0].decode("latin-1", errors="ignore").strip()
        if "200" in first:
            return True, first
        return False, f"CONNECT_BAD_{first or 'NO_RESP'}"

    except socket.timeout:
        return False, "CONNECT_TIMEOUT"

    except Exception as e:
        msg = str(e) or type(e).__name__
        return False, f"CONNECT_EXC_{msg}"

    finally:
        with suppress(Exception):
            if s:
                s.close()


def start_driver_with_proxy(proxy: str) -> webdriver.Chrome:
    opt = Options()
    if HEADLESS:
        # 新旧 headless 都兼容一下
        opt.add_argument("--headless=new")
    opt.add_argument(f"--proxy-server=http://{proxy}")
    opt.add_argument("--proxy-bypass-list=<-loopback>")
    opt.add_argument("--disable-quic")
    opt.add_argument("--ignore-certificate-errors")
    opt.add_argument("--no-sandbox")
    opt.add_argument("--disable-dev-shm-usage")
    opt.add_argument("--window-size=1280,900")
    # 每次独立 profile，避免“上一次代理的状态污染”导致秒退
    opt.add_argument(f"--user-data-dir=/tmp/selenium_test_profile_{int(time.time())}_{os.getpid()}")

    driver_path = os.path.join(os.path.dirname(__file__), "chromedriver")
    service = Service(executable_path=driver_path)
    driver = webdriver.Chrome(service=service, options=opt)
    driver.set_page_load_timeout(TIMEOUT_SEC)
    return driver


def main() -> None:
    print(f"[CFG] POOL={POOL_URL} URL={URL} TIMEOUT={TIMEOUT_SEC} TRIES={TRIES} HEADLESS={HEADLESS} DELETE_BAD={DELETE_BAD}")

    tested = 0
    last_err = ""
    empty_count = 0

    while tested < TRIES:
        proxy = get_proxy_from_pool(timeout=min(6.0, TIMEOUT_SEC))
        if not proxy:
            empty_count += 1
            print(f"[POOL] empty ({empty_count}) -> sleep")
            if empty_count >= 10:
                print("[FINAL] proxy_pool keeps empty (check schedule/server and redis)")
                sys.exit(2)
            time.sleep(2)
            continue

        empty_count = 0

        if looks_like_socks(proxy):
            print(f"[SKIP] socks-like proxy={proxy} -> skip")
            continue

        ok, msg = connect_precheck_http_tunnel(proxy, timeout=min(6.0, TIMEOUT_SEC))
        if not ok:
            print(f"[BAD] proxy={proxy} tunnel_precheck={msg} -> skip")
            try_delete_proxy(proxy)
            continue

        tested += 1
        print(f"[TEST] {tested}/{TRIES} proxy={proxy} tunnel={msg}")

        driver = None
        try:
            driver = start_driver_with_proxy(proxy)

            # warmup：自动 cookie
            driver.get("https://you.ctrip.com/")
            time.sleep(1.0)

            # 详情页
            driver.get(URL)

            # 抓 name
            t0 = time.time()
            name = ""
            while time.time() - t0 < TIMEOUT_SEC:
                with suppress(Exception):
                    el = driver.find_element(By.XPATH, XPATH_NAME)
                    name = (el.text or "").strip()
                    if name:
                        break
                time.sleep(0.2)

            title = (driver.title or "").strip()
            if name:
                print(f"[OK] proxy={proxy}")
                print(f"[OK] title={title}")
                print(f"[OK] name={name}")
                with suppress(Exception):
                    cks = driver.get_cookies() or []
                    print(f"[OK] cookies_count={len(cks)}")
                with suppress(Exception):
                    src = driver.page_source or ""
                    print("[HTML_HEAD]" + src[:1200].replace("\n", " "))
                sys.exit(0)

            last_err = f"name empty | title='{title}'"
            print(f"[FAIL] proxy={proxy} {last_err}")
            with suppress(Exception):
                src = driver.page_source or ""
                print("[HTML_HEAD]" + src[:1200].replace("\n", " "))

        except TimeoutException as e:
            last_err = f"TimeoutException: {e}"
            print(f"[FAIL] proxy={proxy} {last_err}")

        except WebDriverException as e:
            m = getattr(e, "msg", "") or repr(e)
            last_err = f"WebDriverException: {m.splitlines()[0]}"
            print(f"[FAIL] proxy={proxy} {last_err}")

        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            print(f"[FAIL] proxy={proxy} {last_err}")

        finally:
            with suppress(Exception):
                if driver:
                    driver.quit()

        time.sleep(1)

    print(f"[FINAL] FAIL after {TRIES} proxies | last_err={last_err}")
    sys.exit(1)


if __name__ == "__main__":
    main()