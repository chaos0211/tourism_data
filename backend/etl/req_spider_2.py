import requests
import pandas as pd
import time
import random
import csv
import os
import json

# ================= 配置区域 =================
# 1. 必填：将浏览器获取的 Cookie 粘贴在下面引号内
USER_COOKIE = 'GUID=09031166118761420759; _RSG=2FaJY9neKt0V4Krr2BV2I8; _RDG=28629416c7968b29e714fe9c07ac328f38; _RGUID=0dd4a312-624e-43c2-8482-7cb0b5d5411f; _bfaStatusPVSend=1; UBT_VID=1742191700447.45u3j4; _abtest_userid=e8c5aa71-391b-46ef-ba71-eb2fc6d230c6; MKT_CKID=1752763014049.9hfi6.lqwr; _ga=GA1.1.1664875116.1752814289; FlightIntl=Search=[%22SZX|%E6%B7%B1%E5%9C%B3(SZX)|30|SZX|480%22%2C%22WUH|%E6%AD%A6%E6%B1%89(WUH)|477|WUH|480%22%2C%222025-07-18%22]; _RF1=240e%3A36c%3Ad7c%3Aab02%3A28b8%3Ae353%3A71b0%3A69a7; nfes_isSupportWebP=1; _gcl_aw=GCL.1765527238.EAIaIQobChMI2uyxus23kQMVyeUWBR3KGia1EAAYAyAAEgI2WfD_BwE; StartCity_Pkg=PkgStartCity=477; ibulocale=zh_cn; cookiePricesDisplayed=CNY; _ga_9BZF483VNQ=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; _ga_5DVRDQD429=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h451998141; _ga_B77BES1Z8Z=GS2.1.s1766091300$o3$g0$t1766091307$j53$l0$h0; nfes_isSupportWebP=1; _bfaStatus=send; Hm_lvt_a8d6737197d542432f4ff4abc6e06384=1766091298,1766369170,1766408983,1766441838; _ubtstatus=%7B%22vid%22%3A%221742191700447.45u3j4%22%2C%22sid%22%3A45%2C%22pvid%22%3A12%2C%22pid%22%3A600001375%7D; IBU_showtotalamt=2; ibulanguage=CN; _bfa=1.1742191700447.45u3j4.1.1767716664108.1767716682086.91.2.290510; _jzqco=%7C%7C%7C%7C%7C1.1009264209.1752763014028.1767716664924.1767716682688.1767716664924.1767716682688.0.0.0.562.562'

# 2. 目标参数
POI_ID = 56364
MAX_PAGES = 50  # 建议先设小一点测试，比如 5 页
OUTPUT_FILE = 'ctrip_reviews_tianjin_eye_v2.csv'
# ===========================================

# 模拟手机端的请求头
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1',
    'Origin': 'https://m.ctrip.com',
    'Referer': f'https://m.ctrip.com/webapp/you/sight/tianjin154/{POI_ID}.html',
    'Content-Type': 'application/json;charset=UTF-8',
    'Cookie': USER_COOKIE
}


def fetch_reviews(page_index):
    # 更换为 H5 移动端接口，这个接口通常比 PC 端更稳定
    url = "https://m.ctrip.com/restapi/soa2/12530/json/viewCommentList"

    payload = {
        "arg": {
            "poiId": POI_ID,
            "pageIndex": page_index,
            "pageSize": 10,
            "sortType": 3,  # 3通常代表最新或默认排序
            "sourceType": 1,
            "starType": 0
        },
        "head": {
            "cid": "09031014111431397682",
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
    reviews_list = []

    # 检查数据结构
    if not data or 'result' not in data:
        return reviews_list

    # 注意：H5接口的 items 有时在 result 下，有时在 result['items'] 下
    # 这里的 data['result']['items'] 是列表
    items = data['result'].get('items', [])

    if not items:
        return reviews_list

    for item in items:
        try:
            # 提取字段 (H5 接口字段可能略有不同，这里做了兼容)
            user_name = item.get('userInfo', {}).get('userNick', '匿名用户')
            user_avatar = item.get('userInfo', {}).get('userImage', '')
            content = item.get('content', '')

            # 图片处理
            images = item.get('images', [])
            image_urls = [img.get('url', '') for img in images if img.get('url')]
            image_str = ",".join(image_urls)

            # IP属地
            ip_location = item.get('ipLocatedName', '未知')

            review_data = {
                '用户名称': user_name,
                '用户头像': user_avatar,
                '评论内容': content.replace('\n', ' ').replace('\r', ''),
                '评论图片': image_str,
                'IP属地': ip_location
            }
            reviews_list.append(review_data)

        except Exception as e:
            print(f"解析单条出错: {e}")
            continue

    return reviews_list


def save_to_csv(data_list, filename):
    file_exists = os.path.isfile(filename)
    with open(filename, mode='a', newline='', encoding='utf-8-sig') as f:
        fieldnames = ['用户名称', '用户头像', '评论内容', '评论图片', 'IP属地']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(data_list)


def main():
    if len(USER_COOKIE) < 10:
        print("❌ 错误：请先在代码的 USER_COOKIE 变量中填入真实的 Cookie！")
        return

    print(f"开始爬取 (H5接口) 景点ID {POI_ID} ...")

    for page in range(1, MAX_PAGES + 1):
        print(f"正在请求第 {page} 页...")

        json_data = fetch_reviews(page)

        # 调试打印：如果还是获取不到，可以取消下面这行的注释看具体返回了什么
        # print(json.dumps(json_data, ensure_ascii=False))

        # 检查是否被封或结束
        if not json_data or 'result' not in json_data:
            print("❌ 返回数据格式错误，可能被反爬或Cookie失效。")
            break

        # 检查是否有数据
        items = json_data['result'].get('items', [])
        if not items:
            print("✅ 数据列表为空，已到达最后一页，爬取结束。")
            break

        parsed_data = parse_reviews(json_data)
        save_to_csv(parsed_data, OUTPUT_FILE)

        print(f"第 {page} 页保存成功，本页 {len(parsed_data)} 条。")

        # 随机等待，模拟真人操作
        time.sleep(random.uniform(3, 6))


if __name__ == "__main__":
    main()