import requests
import pandas as pd
import time
import random
import csv
import os
import json

# 配置参数
MAX_PAGES = 10  # 最大爬取页数
POI_ID = 56364  # 景点ID (从URL中提取: tianjin154/56364.html)
DISTRICT_ID = "tianjin154"  # 地区ID (从URL中提取: tianjin154)
OUTPUT_FILE = 'ctrip_reviews_tianjin_eye.csv'

# 请求头 (User-Agent 必须设置，建议使用浏览器开发者工具获取真实的 Cookie)
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Origin': 'https://you.ctrip.com',
    'Referer': f'https://you.ctrip.com/sight/{DISTRICT_ID}/{POI_ID}.html',
    'Content-Type': 'application/json;charset=UTF-8',
    # 注意：如果爬取不到数据，通常是因为携程校验了 Cookie。
    # 请在浏览器登录携程，按F12打开开发者工具，复制请求中的 Cookie 填入下方
    'Cookie': 'GUID=09031166118761420759; _RSG=2FaJY9neKt0V4Krr2BV2I8; _RDG=28629416c7968b29e714fe9c07ac328f38; _RGUID=0dd4a312-624e-43c2-8482-7cb0b5d5411f; _bfaStatusPVSend=1; UBT_VID=1742191700447.45u3j4; _abtest_userid=e8c5aa71-391b-46ef-ba71-eb2fc6d230c6; MKT_CKID=1752763014049.9hfi6.lqwr; _ga=GA1.1.1664875116.1752814289; FlightIntl=Search=[%22SZX|%E6%B7%B1%E5%9C%B3(SZX)|30|SZX|480%22%2C%22WUH|%E6%AD%A6%E6%B1%89(WUH)|477|WUH|480%22%2C%222025-07-18%22]; _RF1=240e%3A36c%3Ad7c%3Aab02%3A28b8%3Ae353%3A71b0%3A69a7; nfes_isSupportWebP=1; _gcl_aw=GCL.1765527238.EAIaIQobChMI2uyxus23kQMVyeUWBR3KGia1EAAYAyAAEgI2WfD_BwE; StartCity_Pkg=PkgStartCity=477; ibulocale=zh_cn; cookiePricesDisplayed=CNY; _ga_9BZF483VNQ=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; _ga_5DVRDQD429=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h451998141; _ga_B77BES1Z8Z=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; nfes_isSupportWebP=1; _bfaStatus=send; Hm_lvt_a8d6737197d542432f4ff4abc6e06384=1766091298,1766369170,1766408983,1766441838; _ubtstatus=%7B%22vid%22%3A%221742191700447.45u3j4%22%2C%22sid%22%3A45%2C%22pvid%22%3A12%2C%22pid%22%3A600001375%7D; IBU_showtotalamt=2; ibulanguage=CN; _bfa=1.1742191700447.45u3j4.1.1767716664108.1767716682086.91.2.290510; _jzqco=%7C%7C%7C%7C%7C1.1009264209.1752763014028.1767716664924.1767716682688.1767716664924.1767716682688.0.0.0.562.562'
}


def fetch_reviews(page_index):
    """
    发送请求获取单页评论数据
    携程评论接口通常是 POST 请求
    """
    url = "https://m.ctrip.com/restapi/soa2/13444/json/getCommentCollapseList"

    # 构造请求载荷 (Payload)
    # 这些参数是通过分析浏览器 Network 选项卡中的请求获得的
    payload = {
        "arg": {
            "channelType": 2,
            "collapseType": 0,
            "commentTagId": 0,
            "pageIndex": page_index,
            "pageSize": 10,  # 每页通常10条
            "poiId": POI_ID,
            "sourceType": 1,
            "sortType": 3,
            "starType": 0
        },
        "head": {
            "cid": "09031014111431397682",  # 模拟设备ID
            "ctok": "",
            "cver": "1.0",
            "lang": "01",
            "sid": "8888",
            "syscode": "09",
            "auth": "",
            "xsid": "",
            "extension": []
        }
    }

    try:
        response = requests.post(url, headers=HEADERS, json=payload, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            print(f"请求失败，状态码: {response.status_code}")
            return None
    except Exception as e:
        print(f"请求异常: {e}")
        return None


def parse_reviews(data):
    """
    解析 JSON 数据提取字段
    """
    reviews_list = []
    print("爬到内容了没有", data)

    if not data or 'result' not in data or 'items' not in data['result']:
        return reviews_list

    items = data['result']['items']

    for item in items:
        try:
            # 提取字段
            user_name = item.get('userInfo', {}).get('userNick', '匿名用户')
            user_avatar = item.get('userInfo', {}).get('userImage', '')
            content = item.get('content', '')

            # 图片处理
            images = item.get('images', [])
            image_urls = [img.get('url', '') for img in images if img.get('url')]
            image_str = ",".join(image_urls)  # 用逗号隔开

            # IP属地 (携程接口中不一定直接包含IP属地，有时在 content 结尾或 tag 中，这里尝试获取发布地)
            # 注意：携程API返回结构经常变化，ipLocatedName 字段可能不存在，需根据实际返回调整
            ip_location = item.get('ipLocatedName', '未知')

            review_data = {
                '用户名称': user_name,
                '用户头像': user_avatar,
                '评论内容': content.replace('\n', ' '),  # 去除换行符以免破坏CSV格式
                '评论图片': image_str,
                'IP属地': ip_location
            }
            reviews_list.append(review_data)

        except Exception as e:
            print(f"解析单条评论出错: {e}")
            continue

    return reviews_list


def save_to_csv(data_list, filename):
    """
    追加写入 CSV 文件
    """
    file_exists = os.path.isfile(filename)

    with open(filename, mode='a', newline='', encoding='utf-8-sig') as f:
        fieldnames = ['用户名称', '用户头像', '评论内容', '评论图片', 'IP属地']
        writer = csv.DictWriter(f, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()  # 如果文件不存在，写入表头

        writer.writerows(data_list)


def main():
    print(f"开始爬取景点ID {POI_ID} 的评论...")

    total_crawled = 0

    for page in range(1, MAX_PAGES + 1):
        print(f"正在爬取第 {page} 页...")

        # 1. 请求数据
        json_data = fetch_reviews(page)
        print("请求数据的结果:", json_data)

        # 2. 检查数据有效性及翻页终止条件
        if not json_data or 'result' not in json_data or not json_data['result'].get('items'):
            print("未获取到数据或已到达最后一页，停止爬取。")
            break

        # 3. 解析数据
        parsed_data = parse_reviews(json_data)

        if not parsed_data:
            print("当前页解析为空，停止爬取。")
            break

        # 4. 存入CSV
        save_to_csv(parsed_data, OUTPUT_FILE)

        count = len(parsed_data)
        total_crawled += count
        print(f"第 {page} 页爬取成功，保存 {count} 条数据。")

        # 5. 随机延时 (防止被封IP)
        sleep_time = random.uniform(2, 5)
        time.sleep(sleep_time)

    print(f"\n爬取结束！共获取 {total_crawled} 条评论。")
    print(f"文件已保存至: {os.path.abspath(OUTPUT_FILE)}")


if __name__ == "__main__":
    main()