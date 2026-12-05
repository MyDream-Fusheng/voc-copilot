import json
import os
import time
import urllib.request

APP_ID = "6450364080"
OUTPUT_PATH = "data/raw/reviews_raw.json"

HEADERS = {
    "Origin": "https://apps.apple.com",
    "Referer": "https://apps.apple.com/",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
}

GLOBAL_STOREFRONTS = [
    ("us", "US", 1000),  # 美国主力站
    ("gb", "GB", 200),   # 英国站
    ("ca", "CA", 160),   # 加拿大站
    ("au", "AU", 120),   # 澳大利亚站
    ("de", "DE", 160),   # 德国站（德语原声）
    ("fr", "FR", 160),   # 法国站（法语原声）
    ("jp", "JP", 240),   # 日本站（日语原声）
    ("es", "ES", 120),   # 西班牙站（西语原声）
    ("kr", "KR", 120),   # 韩国站（韩语原声）
]


def _get_json_with_retry(url, retries=3):
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            if "404" in str(e) or "nodename nor servname" in str(e):
                raise
            time.sleep(0.8 * (attempt + 1))
    raise last_err


def fetch_global_appstore_reviews():
    reviews = []
    seen_pids = set()
    country_counts = {}

    # 断点续采：完整保留已入库的全部评论（含 PLAUD_AS_001..300 基准 ID），仅增量补齐未采完站点
    if os.path.exists(OUTPUT_PATH):
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            existing = json.load(f)
        for r in existing:
            c = r.get("country", "US")
            r["country"] = c
            reviews.append(r)
            seen_pids.add(str(r["platform_id"]))
            country_counts[c] = country_counts.get(c, 0) + 1
        print(f"已加载本地已有样本 {len(reviews)} 条，开始断点续采补齐 9 国语料...")

    for store_code, country_tag, max_limit in GLOBAL_STOREFRONTS:
        already = country_counts.get(country_tag, 0)
        start_offset = (already // 20) * 20
        if start_offset >= max_limit:
            continue
        added_this_country = 0

        for offset in range(start_offset, max_limit, 20):
            url = (
                f"https://apps.apple.com/api/apps/v1/catalog/{store_code}/apps/{APP_ID}/reviews"
                f"?platform=web&limit=20&sort=recent&offset={offset}"
            )
            try:
                raw_data = _get_json_with_retry(url)
            except Exception as e:
                print(f"[{country_tag}] 翻至 offset={offset} 到底结束（{e}）")
                break

            items = raw_data.get("data", [])
            if not items:
                break

            for item in items:
                pid = str(item.get("id", ""))
                if not pid or pid in seen_pids:
                    continue
                seen_pids.add(pid)
                attr = item.get("attributes", {})
                title = (attr.get("title") or "").strip()
                body = (attr.get("review") or "").strip()
                if not body and not title:
                    continue
                added_this_country += 1
                seq_num = country_counts.get(country_tag, 0) + 1
                country_counts[country_tag] = seq_num
                reviews.append({
                    "review_id": f"PLAUD_{country_tag}_{seq_num:03d}",
                    "platform_id": pid,
                    "source": f"{country_tag}_AppStore",
                    "country": country_tag,
                    "rating": int(attr.get("rating", 0)),
                    "date": (attr.get("date") or "")[:10],
                    "text": f"{title}. {body}" if title else body,
                })

            time.sleep(0.28)

        print(f"  -> [{country_tag}] 本轮新增 {added_this_country} 条（该站累计 {country_counts.get(country_tag, 0)} 条）")

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(reviews, f, indent=2, ensure_ascii=False)

    low_star = sum(1 for r in reviews if r["rating"] <= 3)
    mid_star = sum(1 for r in reviews if r["rating"] == 4)
    print(f"\n✅ 全球 9 国采集完成！总计 {len(reviews)} 条真实评价（1~3星中差评 {low_star} 条，4星 {mid_star} 条）")
    print("各国分布:", json.dumps(country_counts, ensure_ascii=False))


if __name__ == "__main__":
    fetch_global_appstore_reviews()
