import time
import json
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import os
from selenium.webdriver.chrome.service import Service
import csv
import re

# ================= 配置区域 =================
LIST_URL = "https://you.ctrip.com/sight/chengdu104.html"
HEADERS_FILE = "headers.txt"


# ===========================================

def parse_headers(file_path):
    """
    从txt文件中读取User-Agent和Cookie
    """
    headers_data = {"user_agent": None, "cookies": {}}

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # 分割键值对
            if ": " in line:
                key, value = line.split(": ", 1)

                if key.lower() == "user-agent":
                    headers_data["user_agent"] = value
                elif key.lower() == "cookie":
                    # 解析Cookie字符串为字典
                    cookie_items = value.split(';')
                    for item in cookie_items:
                        if '=' in item:
                            c_key, c_val = item.strip().split('=', 1)
                            headers_data["cookies"][c_key] = c_val

        return headers_data
    except Exception as e:
        print(f"读取headers.txt失败: {e}")
        return None


def init_driver(user_agent):
    """
    初始化Selenium Driver，配置反爬参数
    """
    current_dir = os.path.dirname(os.path.abspath(__file__))
    driver_path = os.path.join(current_dir, "chromedriver")
    service = Service(driver_path)

    chrome_options = Options()
    # 设置 User-Agent
    if user_agent:
        chrome_options.add_argument(f'user-agent={user_agent}')

    # 隐藏自动化控制特征
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)

    # 如果需要无头模式（不显示浏览器界面），取消下面注释
    # chrome_options.add_argument('--headless')

    print(f"[DEBUG] using chromedriver: {driver_path}")
    driver = webdriver.Chrome(service=service, options=chrome_options)

    # 进一步屏蔽webdriver特征
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            })
        """
    })

    return driver


def add_cookies_to_driver(driver, cookies_dict):
    """
    Selenium需要在访问域名后才能添加Cookie
    """
    # 先访问一次携程主域名，以便写入Cookie
    driver.get("https://you.ctrip.com")

    for name, value in cookies_dict.items():
        try:
            driver.add_cookie({'name': name, 'value': value, 'domain': '.ctrip.com'})
        except Exception:
            # 部分cookie可能domain不匹配，忽略
            pass

    # 刷新页面或重新访问目标页以生效
    time.sleep(1)


def scrape_list_page(driver):
    """采集当前列表页的所有景点详情链接（单页）"""
    links = []

    # 等待列表元素加载
    try:
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located(
                (By.XPATH, "//div[contains(@class, 'titleModule_name')]//a")
            )
        )
    except TimeoutException:
        print("当前列表页加载超时，可能需要验证码或 Cookie 失效，跳过该页。")
        return links

    # 适当滚动触发懒加载
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight/2);")
    time.sleep(1)
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(1)

    # 查找当前页的所有景点链接
    sight_items = driver.find_elements(
        By.XPATH,
        "//div[contains(@class, 'titleModule_name')]//a"
    )

    for item in sight_items:
        url = item.get_attribute('href')
        if url:
            print("[DETAIL-URL]", url)
            links.append(url)

    print(f"当前列表页采集完成，共找到 {len(links)} 个景点链接。")
    return links


def scrape_detail_page(driver, url):
    """
    采集详情页具体字段
    """
    print(f"正在采集详情页: {url}")
    driver.get(url)
    time.sleep(2)  # 稍微等待页面渲染

    data = {
        "url": url,
        "title": "N/A",
        "score": "N/A",
        "review_count": "N/A",
        "rank_info": "N/A",
        "heat_score": "N/A"
    }

    try:
        # 1. 标题 (Title)
        # 通常是 h1 标签
        try:
            title_elem = driver.find_element(By.TAG_NAME, "h1")
            data["title"] = title_elem.text.strip()
        except:
            pass

        # 2. 评分 (Score)
        # 结构：位于评论模块下，id="commentModule"，span.class="averageScore"
        try:
            score_elem = driver.find_element(
                By.XPATH,
                "//*[@id='commentModule']//span[contains(@class,'averageScore')]"
            )
            data["score"] = score_elem.text.strip()
        except Exception:
            # 备用方案，保持原有的容错逻辑
            try:
                score_elem = driver.find_element(By.CLASS_NAME, "score")
                data["score"] = score_elem.text.strip()
            except Exception:
                try:
                    score_elem = driver.find_element(
                        By.XPATH,
                        "//div[contains(@class,'commentScore')]//span"
                    )
                    data["score"] = score_elem.text.strip()
                except Exception:
                    pass

        # 3. 点评数 (Review Count)
        # 使用评论模块下的 hotTags 区域，比如：全部(95747) 好评(...) 消费后评价(...) 差评(...)
        try:
            hot_tags_elem = driver.find_element(
                By.XPATH,
                "//*[@id='commentModule']//div[contains(@class,'hotTags')]"
            )
            hot_text = hot_tags_elem.text.strip()
            # 直接保存整段文本，后续可在分析阶段再按括号拆分各类型数量
            data["review_count"] = hot_text
        except Exception:
            # 兼容旧逻辑：查找包含"条点评"的元素
            try:
                review_elem = driver.find_element(
                    By.XPATH,
                    "//span[contains(text(), '条点评')]"
                )
                data["review_count"] = review_elem.text.strip()
            except Exception:
                pass

        # 4. 排行榜信息 (Rank Info)
        # 结构通常是 "2026全球100必打卡..."
        try:
            # 尝试查找榜单相关的容器，类名可能包含 rank
            rank_elem = driver.find_element(By.XPATH, "//div[contains(@class, 'rankText')]")
            data["rank_info"] = rank_elem.text.strip()
        except:
            # 备用：查找包含"必打卡"或"榜"字的元素
            try:
                rank_elem = driver.find_element(By.XPATH, "//div[contains(text(), '必打卡') or contains(text(), '榜')]")
                data["rank_info"] = rank_elem.text.strip()
            except:
                pass

        # 5. 热度 (Heat Score)
        # 结构：<div class="heatScoreView"><div class="heatScoreText">9.4</div></div>
        try:
            heat_elem = driver.find_element(
                By.XPATH,
                "//*[@id='commentModule']//div[contains(@class,'heatScoreText')]"
            )
            data["heat_score"] = heat_elem.text.strip()
        except Exception:
            # 备用：在全局范围内尝试一次
            try:
                heat_elem = driver.find_element(
                    By.XPATH,
                    "//div[contains(@class,'heatScoreText')]"
                )
                data["heat_score"] = heat_elem.text.strip()
            except Exception:
                pass

    except Exception as e:
        print(f"采集页面元素时发生错误: {e}")

    return data


def main():
    # 1. 解析 Headers
    headers = parse_headers(HEADERS_FILE)
    if not headers:
        print("请检查 headers.txt 文件是否存在且格式正确。")
        return

    # 2. 初始化 Driver
    driver = init_driver(headers['user_agent'])

    try:
        # 3. 注入 Cookie
        add_cookies_to_driver(driver, headers['cookies'])

        # 4. 按页采集：每一页先获取该页的链接，再逐个进入详情页，然后通过“下一页”翻页
        max_pages = 5  # 可根据需要调整采集页数
        results = []
        seen = set()

        current_page = 1
        print(f"正在访问列表第 {current_page} 页: {LIST_URL}")
        driver.get(LIST_URL)

        while current_page <= max_pages:
            print(f"开始采集第 {current_page} 页的景点链接…")
            detail_links = scrape_list_page(driver)
            print(f"第 {current_page} 页链接数: {len(detail_links)}")

            # 遍历当前页的详情页
            for link in detail_links:
                if link in seen:
                    continue
                seen.add(link)

                # 解析景点ID（scene_id），例如 https://you.ctrip.com/sight/chengdu104/4341.html?scene=online -> 4341
                scene_id = ""
                try:
                    m = re.search(r"/(\d+)\.html", link)
                    if m:
                        scene_id = m.group(1)
                except Exception:
                    pass

                sight_data = scrape_detail_page(driver, link)
                # 增加景点ID字段
                sight_data["scene_id"] = scene_id
                # 不再需要在结果中保留完整URL，可根据需要删除
                if "url" in sight_data:
                    del sight_data["url"]

                print(f"采集结果: {sight_data}")
                results.append(sight_data)
                print("-" * 50)
                # 返回列表页，继续下一条或下一页
                try:
                    driver.back()
                    # 确保回到列表页并重新加载列表元素
                    WebDriverWait(driver, 10).until(
                        EC.presence_of_element_located(
                            (By.XPATH, "//div[contains(@class, 'titleModule_name')]//a")
                        )
                    )
                except Exception:
                    # 如果返回失败，可以尝试重新打开当前列表首页
                    print("返回列表页失败，尝试重新打开当前列表首页…")
                    driver.get(LIST_URL)
                    WebDriverWait(driver, 10).until(
                        EC.presence_of_element_located(
                            (By.XPATH, "//div[contains(@class, 'titleModule_name')]//a")
                        )
                    )
                # 简单休眠，防止被封
                time.sleep(2)

            # 尝试点击“下一页”进入下一页
            current_page += 1
            if current_page > max_pages:
                print("已达到设定的最大页数，停止翻页。")
                break

            print(f"尝试跳转到第 {current_page} 页（通过“下一页”按钮）…")
            try:
                # 滚动到底部，确保分页区域出现在视窗中
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(1)

                # Ant Design 分页组件的“下一页”通常为 li.ant-pagination-next 下的 a.ant-pagination-item-link
                next_btn = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable(
                        (By.XPATH, "//li[contains(@class,'ant-pagination-next')]/a[contains(@class,'ant-pagination-item-link')]")
                    )
                )
                driver.execute_script("arguments[0].click();", next_btn)
                time.sleep(2)

                # 确保新一页的列表加载完成
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located(
                        (By.XPATH, "//div[contains(@class, 'titleModule_name')]//a")
                    )
                )
            except TimeoutException:
                print("未找到“下一页”按钮，可能没有更多页面或被反爬限制，停止翻页。")
                break

        # 6. 保存结果到 CSV 文件
        if results:
            csv_file = "sights.csv"
            fieldnames = ["scene_id", "title", "score", "review_count", "rank_info", "heat_score"]
            try:
                with open(csv_file, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for row in results:
                        writer.writerow({k: row.get(k, "") for k in fieldnames})
                print(f"数据已保存到 {csv_file}")
            except Exception as e:
                print(f"保存 CSV 时发生错误: {e}")

    except Exception as e:
        print(f"运行过程中发生错误: {e}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()