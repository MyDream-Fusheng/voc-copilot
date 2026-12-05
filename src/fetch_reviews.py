import csv
import json
import os
import sys
import time
import urllib.request

PLAUD_APP_ID = "6450364080"
INSTA360_APP_ID = "1491299654"

HEADERS = {
    "Origin": "https://apps.apple.com",
    "Referer": "https://apps.apple.com/",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
}

DEFAULT_GLOBAL_STOREFRONTS = [
    ("us", "US", 1000),
    ("gb", "GB", 200),
    ("ca", "CA", 160),
    ("au", "AU", 120),
    ("de", "DE", 160),
    ("fr", "FR", 160),
    ("jp", "JP", 240),
    ("es", "ES", 120),
    ("kr", "KR", 120),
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


def fetch_appstore_reviews(
    app_id=PLAUD_APP_ID,
    prefix="PLAUD",
    output_path="data/raw/reviews_raw.json",
    storefronts=None,
    csv_output_path=None,
):
    """通用多国 App Store 评论拉取器：支持断点续采、自动去重，并可同步导出供网页端模式 B 上传的 CSV。"""
    target_stores = storefronts or DEFAULT_GLOBAL_STOREFRONTS
    reviews = []
    seen_pids = set()
    country_counts = {}

    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            existing = json.load(f)
        for r in existing:
            c = r.get("country", "US")
            r["country"] = c
            reviews.append(r)
            seen_pids.add(str(r["platform_id"]))
            country_counts[c] = country_counts.get(c, 0) + 1
        print(f"已加载本地已有样本 {len(reviews)} 条，开始断点续采补齐多国语料...")

    for store_code, country_tag, max_limit in target_stores:
        already = country_counts.get(country_tag, 0)
        start_offset = (already // 20) * 20
        if start_offset >= max_limit:
            continue
        added_this_country = 0

        for offset in range(start_offset, max_limit, 20):
            url = (
                f"https://apps.apple.com/api/apps/v1/catalog/{store_code}/apps/{app_id}/reviews"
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
                    "review_id": f"{prefix}_{country_tag}_{seq_num:03d}",
                    "platform_id": pid,
                    "source": f"{country_tag}_AppStore",
                    "country": country_tag,
                    "rating": int(attr.get("rating", 0)),
                    "date": (attr.get("date") or "")[:10],
                    "text": f"{title}. {body}" if title else body,
                })

            time.sleep(0.25)

        print(f"  -> [{country_tag}] 本轮新增 {added_this_country} 条（该站累计 {country_counts.get(country_tag, 0)} 条）")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(reviews, f, indent=2, ensure_ascii=False)

    if csv_output_path:
        os.makedirs(os.path.dirname(csv_output_path), exist_ok=True)
        with open(csv_output_path, "w", encoding="utf-8-sig", newline="") as cf:
            writer = csv.DictWriter(cf, fieldnames=["review_id", "country", "rating", "date", "text"])
            writer.writeheader()
            for r in reviews:
                writer.writerow({k: r.get(k, "") for k in ["review_id", "country", "rating", "date", "text"]})

    low_star = sum(1 for r in reviews if r["rating"] <= 3)
    mid_star = sum(1 for r in reviews if r["rating"] == 4)
    print(f"\n✅ 采集完成！总计 {len(reviews)} 条真实评价（1~3星中差评 {low_star} 条，4星 {mid_star} 条）")
    print("各国分布:", json.dumps(country_counts, ensure_ascii=False))
    return reviews


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "plaud"
    if target == "insta360":
        insta_stores = [
            ("us", "US", 240),
            ("gb", "GB", 60),
            ("jp", "JP", 80),
            ("de", "DE", 60),
            ("fr", "FR", 60),
        ]
        fetch_appstore_reviews(
            app_id=INSTA360_APP_ID,
            prefix="INSTA",
            output_path="data/raw/insta360_reviews.json",
            storefronts=insta_stores,
            csv_output_path="data/raw/insta360_reviews.csv",
        )
    else:
        fetch_appstore_reviews()
