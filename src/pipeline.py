from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import threading
import time

try:
    from src.guardrails import (
        _has_non_latin_script,
        _semantic_weight,
        load_taxonomy,
        normalize_for_match,
        should_send_to_llm,
        verify_llm_output,
    )
    from src.llm_client import call_llm_json, load_local_env
except ImportError:
    from guardrails import (
        _has_non_latin_script,
        _semantic_weight,
        load_taxonomy,
        normalize_for_match,
        should_send_to_llm,
        verify_llm_output,
    )
    from llm_client import call_llm_json, load_local_env

MULTI_ISSUE_CUE_RE = re.compile(
    r"\b(also|second|secondly|another|furthermore|plus|either|moreover|besides)\b",
    re.IGNORECASE,
)


def build_system_prompt(taxonomy_config):
    """归因上岗手册生成器：从外部品类配置卡动态拼装跨品类通用「四步递进研判漏斗」（v1.0 正式版）"""
    product_name = taxonomy_config["product_name"]
    tag_lines = [
        f"- {t['tag_code']}（{t['name_zh']}）：{t['definition']}"
        for t in taxonomy_config["tags"]
    ]
    tags_block = "\n".join(tag_lines)

    return (
        f"你是面向「{product_name}」的资深海外用户反馈（VoC）脱水归因审计专家。\n"
        "请仔细阅读单条用户评论（可能为英语、俄语、韩语、西班牙语等任意语种），严格遵循下方【四步递进研判协议】输出 JSON。\n\n"
        "【四步递进研判协议（跨品类通用标准）】\n"
        "第一步（先验资格与非研发分流）：\n"
        "  - 若评论通篇均为赞美、不含任何故障或改进点 -> 设 is_pure_positive 为 true，issues 为 [] 并结束；\n"
        "  - 若评论者明显尚未购买实体硬件（仅下载免费 App 抱怨需先买硬件或不能白嫖手机麦克风），或唯一槽点仅为快递物流发货派送（shipping）-> 唯一输出 NOISE_Non_Product_Issue 并结束；\n"
        "  - 若整条评论仅有空洞情绪词而无法定位到任何具体软硬件模块或收费制度 -> 唯一输出 NOISE_Pure_Emotion 并结束。\n"
        "第二步（首尾逐句扫描 + 剥离「投入背景—触发根因—后果气话」因果链）：\n"
        "  - 从首句到末句完整扫描：切勿遗漏长评论开头提到的硬件本体停录/换新机故障，也切勿忽略 4~5 星好评中用温和语气指出的硬件短板（如机身无电量显示、按键指示灯反直觉、专用充电线不便）；\n"
        "  - 严格剥离同一件事的前因后果：用户常按「前因背景（我花了高价/买了年费订阅/众筹支持）→ 核心触发根因（某具体功能故障或被移除）→ 后果感叹（钱白花了/整体体验倒退/官方不在乎老用户/我要退订/想退款退货）」行文。对于同一条因果链，【只准标记中间那个核心触发根因】，严禁把前面的购机付费背景或后面的“白花钱/体验倒退/要退订/想退款”额外拆成价格、UI倒退或客服标签！\n"
        "  - 仅当用户独立批评「硬件外还要额外收订阅费、套餐额度不够用、强制升档」本身时，才标定价付费墙标签；仅当用户实际联系了客服且遭遇机器人敷衍、推诿或已申请退款仍被拒时，才标客服标签。\n"
        "第三步（按底层研发归属精准派单）：\n"
        "  - 当字面出现交叉词时，不看表面字眼，按每个标签定义中的物理链路与工程归属精准对号入座；若确属具体新发软硬件/合规问题但明显无法归入任何已知子类，归入 OTHER_Emerging_Issue。\n"
        "第四步（原语种完整单句取证）：\n"
        "  - evidence_quote 必须用评论原本语种一字不差摘抄最核心的 1 句连续原话（严禁翻译，严禁改写，严禁使用 ... 删词拼接）。\n\n"
        "【当前品类合法标签白名单】\n"
        f"{tags_block}\n\n"
        "【强制输出 JSON 格式】\n"
        '{\n'
        '  "review_id": "原样填回评论ID",\n'
        '  "is_pure_positive": false,\n'
        '  "issues": [\n'
        '    {\n'
        '      "tag_code": "合法标签码",\n'
        '      "evidence_quote": "原语种一字不差的连续原句摘录",\n'
        '      "summary_zh": "18字以内的中文脱水归因简述"\n'
        '    }\n'
        '  ]\n'
        '}'
    )


ENGLISH_STOREFRONTS = {"US", "GB", "CA", "AU", "NZ", "IE", "SG"}


def _eligible_for_light_triage(review):
    """
    初诊分流器（严格仅放行纯英文短评进 7B 轻量模型）：
    1. 若评论标记了非英语国家站点（如 JP/KR/DE/FR/ES），直接派旗舰专家，严防欧语重音字母误入小模型；
    2. 文本若含任何非 ASCII 字母（如法语 é、德语 ü、西语 ñ、日语、韩语等）或并列词，直接派旗舰专家；
    3. 仅 <=3 个自然句且语义字重 <=150 的纯英文短评进轻量模型初诊。
    """
    country = (review.get("country") or "").strip().upper()
    if country and country not in ENGLISH_STOREFRONTS:
        return False
    text = review.get("text", "")
    if _has_non_latin_script(text) or MULTI_ISSUE_CUE_RE.search(text):
        return False
    if any(ch.isalpha() and ord(ch) > 127 for ch in text):
        return False
    clauses = [c.strip() for c in re.split(r"[.!?;。！？；\n]+", text) if c.strip()]
    if len(clauses) > 3:
        return False
    return _semantic_weight(normalize_for_match(text)) <= 150


def _needs_expert_escalation(review, audit_res, raw_weight):
    """四道异常自动转诊专家死锁（防幻觉报错、防低星反讽漏检、防偷懒标骂街、防残余长句漏第二痛点）"""
    if audit_res["status"] == "PARSE_OR_API_ERROR" or audit_res["blocked_issues"]:
        return True
    rating = review.get("rating")
    verified = audit_res["verified_issues"]
    # 锁2：扣了星（1~4星）却判成无任何痛点（抓反讽暗语！）
    if (rating is not None and int(rating) < 5) and not verified:
        return True
    # 锁3：非极短句（字重>35）却被小模型偷懒打成纯情绪骂街
    if raw_weight > 35 and any(x["tag_code"] == "NOISE_Pure_Emotion" for x in verified):
        return True
    # 锁4：低星差评（1~3星）未被引用覆盖的残余字重 > 75，可能藏有第二痛点未拆出
    if rating is not None and int(rating) <= 3 and verified:
        quoted_w = sum(_semantic_weight(normalize_for_match(x["evidence_quote"])) for x in verified)
        if (raw_weight - quoted_w) > 75:
            return True
    return False


def analyze_single_review(review, sys_prompt, valid_tag_map, model=None):
    """单条评论执行器：支持指定单一模型，或启用 cascade_router 智能级联双向转诊路由"""
    load_local_env()
    light_model = os.environ.get("LLM_MODEL_LIGHT", "Qwen/Qwen2.5-7B-Instruct")
    main_model = os.environ.get("LLM_MODEL_MAIN", "deepseek-ai/DeepSeek-V3")
    selected = model or main_model

    user_prompt = (
        f"review_id: {review['review_id']}\n"
        f"rating: {review.get('rating')} stars\n"
        f"text: {review.get('text', '')}"
    )

    def _call_once(target_m):
        try:
            llm_json, meta = call_llm_json(sys_prompt, user_prompt, model=target_m, temperature=0.0)
            audit = verify_llm_output(review, llm_json, valid_tag_map)
            return audit, meta, None
        except Exception as e:
            return {
                "review_id": review["review_id"],
                "status": "PARSE_OR_API_ERROR",
                "verified_issues": [],
                "blocked_issues": [],
                "error_detail": str(e),
            }, None, str(e)

    if selected != "cascade_router":
        audit, meta, err = _call_once(selected)
        return {
            "audit": audit,
            "telemetries": [meta] if meta else [],
            "route_path": "single_model",
            "error": err,
        }

    # 启用三级级联分诊路由
    raw_w = _semantic_weight(normalize_for_match(review.get("text", "")))
    if _eligible_for_light_triage(review):
        audit_l, meta_l, err_l = _call_once(light_model)
        t_list = [meta_l] if meta_l else []
        # 离线无网报错时不重复发起第二次无网请求
        if err_l and "nodename nor servname" in err_l:
            return {"audit": audit_l, "telemetries": t_list, "route_path": "light_error", "error": err_l}
        if not _needs_expert_escalation(review, audit_l, raw_w):
            return {"audit": audit_l, "telemetries": t_list, "route_path": "tier1_light_resolved", "error": None}
        # 触发四道转诊死锁之一：无缝升级至旗舰专家模型重审（诚实累加两次调用的成本与耗时！）
        audit_m, meta_m, err_m = _call_once(main_model)
        if meta_m:
            t_list.append(meta_m)
        return {"audit": audit_m, "telemetries": t_list, "route_path": "tier1_escalated_to_tier2", "error": err_m}

    audit_m, meta_m, err_m = _call_once(main_model)
    return {
        "audit": audit_m,
        "telemetries": [meta_m] if meta_m else [],
        "route_path": "tier2_main_direct",
        "error": err_m,
    }


def compute_decision_board(raw_reviews, audit_map, taxonomy_config, telemetries, route_counts, wall_sec, skipped_count, mode_label):
    """守恒型边际星级拖拽精算与双轨立项引擎（100% Python 确定性算数）"""
    tag_meta = {t["tag_code"]: t for t in taxonomy_config["tags"]}

    rated_all = [r["rating"] for r in raw_reviews if r.get("rating") is not None]
    raw_avg_rating = round(sum(rated_all) / len(rated_all), 3) if rated_all else None

    noise_reviews = []
    valid_reviews = []
    blocked_cards_log = []
    parse_error_log = []

    for r in raw_reviews:
        rid = r["review_id"]
        rec = audit_map[rid]
        for b in rec.get("blocked_issues", []):
            blocked_cards_log.append({"review_id": rid, **b})
        if rec["status"] == "PARSE_OR_API_ERROR":
            parse_error_log.append({"review_id": rid, "detail": rec.get("error_detail", "")})
            continue
        if rec["status"] == "NOISE_ONLY":
            noise_reviews.append({
                "review_id": rid,
                "rating": r.get("rating"),
                "issues": rec["verified_issues"],
            })
        else:
            valid_reviews.append(r)

    valid_count = len(valid_reviews)
    valid_rated = [r["rating"] for r in valid_reviews if r.get("rating") is not None]
    n_valid_rated = len(valid_rated)
    effective_avg_rating = round(sum(valid_rated) / n_valid_rated, 3) if n_valid_rated else None

    stats = {
        code: {"mention_count": 0, "deficit_sum": 0.0, "ratings": [], "evidences": []}
        for code, meta in tag_meta.items()
        if not meta["is_noise"]
    }

    for r in valid_reviews:
        rid = r["review_id"]
        issues = audit_map[rid]["verified_issues"]
        if not issues:
            continue
        m_i = len(issues)
        rating = r.get("rating")
        deficit_share = (max(0.0, 5.0 - float(rating)) / m_i) if rating is not None else 0.0

        for iss in issues:
            code = iss["tag_code"]
            if code not in stats:
                continue
            stats[code]["mention_count"] += 1
            stats[code]["deficit_sum"] += deficit_share
            if rating is not None:
                stats[code]["ratings"].append(rating)
            stats[code]["evidences"].append({
                "review_id": rid,
                "country": r.get("country") or "N/A",
                "rating": rating,
                "date": r.get("date", ""),
                "summary_zh": iss["summary_zh"],
                "evidence_quote": iss["evidence_quote"],
            })

    ranked_items = []
    for code, st in stats.items():
        if st["mention_count"] == 0:
            continue
        meta = tag_meta[code]
        raw_drag = (st["deficit_sum"] / n_valid_rated) if n_valid_rated else 0.0
        star_drag = 0.0 if raw_drag == 0 else -round(raw_drag, 4)
        avg_r = round(sum(st["ratings"]) / len(st["ratings"]), 2) if st["ratings"] else None

        if star_drag <= -0.10 or (avg_r is not None and avg_r <= 1.5 and st["mention_count"] >= 2):
            priority_tier = "🔴 P0 紧急阻断"
        elif star_drag <= -0.03:
            priority_tier = "🟠 P1 重点排期"
        else:
            priority_tier = "🔵 P2 体验打磨"

        ranked_items.append({
            "tag_code": code,
            "name_zh": meta["name_zh"],
            "department": meta["department"],
            "track": meta["track"],
            "priority_tier": priority_tier,
            "mention_count": st["mention_count"],
            "mention_share_pct": round(st["mention_count"] / max(1, valid_count) * 100, 1),
            "avg_issue_rating": avg_r,
            "star_drag": star_drag,
            "evidences": st["evidences"],
        })

    ranked_items.sort(key=lambda x: (x["star_drag"], -x["mention_count"]))

    # 按国家站点汇总真实均分与差评数（仅对含真实国家标签的数据展示跨区域洞察）
    by_country = {}
    for r in raw_reviews:
        c_code = (r.get("country") or "").strip()
        if not c_code:
            continue
        st_c = by_country.setdefault(c_code, {"country": c_code, "total": 0, "low_star_1_to_3": 0, "ratings": []})
        st_c["total"] += 1
        rt = r.get("rating")
        if rt is not None:
            st_c["ratings"].append(rt)
            if rt <= 3:
                st_c["low_star_1_to_3"] += 1
    country_breakdown = []
    for c_code, st_c in by_country.items():
        avg_c = round(sum(st_c["ratings"]) / len(st_c["ratings"]), 2) if st_c["ratings"] else None
        country_breakdown.append({
            "country": c_code,
            "total": st_c["total"],
            "low_star_1_to_3": st_c["low_star_1_to_3"],
            "avg_rating": avg_c,
        })
    country_breakdown.sort(key=lambda x: -x["total"])

    ttfts = [t["ttft_sec"] for t in telemetries if t]
    in_tok = sum(t["prompt_tokens"] for t in telemetries if t)
    out_tok = sum(t["completion_tokens"] for t in telemetries if t)
    cost = round(sum(t["cost_cny"] for t in telemetries if t), 5)
    fair_cost = round(sum(t.get("fair_cost_cny", t["cost_cny"]) for t in telemetries if t), 5)

    return {
        "product_name": taxonomy_config["product_name"],
        "overview": {
            "total_reviews": len(raw_reviews),
            "countries_covered": len(country_breakdown),
            "skipped_pure_positive_5star": skipped_count,
            "sent_to_llm": len(raw_reviews) - skipped_count,
            "noise_excluded_count": len(noise_reviews),
            "valid_reviews_count": valid_count,
            "raw_avg_rating": raw_avg_rating,
            "effective_avg_rating": effective_avg_rating,
            "rating_uplift_clean": (
                round(effective_avg_rating - raw_avg_rating, 3)
                if (effective_avg_rating is not None and raw_avg_rating is not None)
                else 0.0
            ),
        },
        "country_breakdown": country_breakdown,
        "routing_breakdown": {
            "tier0_skipped_free": skipped_count,
            "tier1_light_resolved": route_counts.get("tier1_light_resolved", 0),
            "tier1_escalated_to_tier2": route_counts.get("tier1_escalated_to_tier2", 0),
            "tier2_main_direct": route_counts.get("tier2_main_direct", 0),
            "single_model_direct": route_counts.get("single_model", 0),
        },
        "guardrail_audit": {
            "blocked_hallucination_or_tag_count": len(blocked_cards_log),
            "parse_or_api_error_count": len(parse_error_log),
            "blocked_details": blocked_cards_log,
            "parse_error_details": parse_error_log,
            "noise_excluded_details": noise_reviews,
        },
        "telemetry": {
            "model_used": mode_label,
            "llm_calls": len(telemetries),
            "wall_clock_sec": round(wall_sec, 2),
            "avg_ttft_sec": round(sum(ttfts) / len(ttfts), 3) if ttfts else 0.0,
            "total_prompt_tokens": in_tok,
            "total_completion_tokens": out_tok,
            "total_cost_cny": cost,
            "commercial_fair_cost_cny": fair_cost,
        },
        "track_a_agile_hotfix": [x for x in ranked_items if x["track"] == "Track_A_Agile_Hotfix"],
        "track_b_hardware_prd": [x for x in ranked_items if x["track"] == "Track_B_Hardware_PRD"],
    }


def run_pipeline(
    reviews,
    config_path="configs/taxonomy_plaud.json",
    model="cascade_router",
    max_workers=8,
    output_path=None,
    cache_path=None,
):
    """四工位串联总入口：纯好评免检 -> 断点续跑校验 -> 智能级联分诊拆标 -> 护栏核验 -> 精算看板"""
    load_local_env()
    taxonomy_config, valid_tag_map = load_taxonomy(config_path)
    sys_prompt = build_system_prompt(taxonomy_config)
    mode_label = model or os.environ.get("LLM_MODEL_MAIN", "deepseek-ai/DeepSeek-V3")

    t0 = time.perf_counter()
    audit_map = {}
    telemetries = []
    route_counts = {}
    to_llm = []

    # 加载断点续跑缓存：已成功处理过的评论（非接口报错）直接复用，避免中断后重头烧钱
    cached_results = {}
    if cache_path and os.path.exists(cache_path):
        with open(cache_path, "r", encoding="utf-8") as cf:
            for line in cf:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    rid = rec["audit"]["review_id"]
                    if rec["audit"].get("status") != "PARSE_OR_API_ERROR":
                        cached_results[rid] = rec
                except Exception:
                    continue

    reused_count = 0
    for r in reviews:
        rid = r["review_id"]
        if not should_send_to_llm(r):
            audit_map[rid] = {
                "review_id": rid,
                "status": "SKIPPED_PURE_POSITIVE_5STAR",
                "verified_issues": [],
                "blocked_issues": [],
            }
        elif rid in cached_results:
            rec = cached_results[rid]
            audit_map[rid] = rec["audit"]
            telemetries.extend(rec.get("telemetries", []))
            rp = rec.get("route_path", "cached")
            route_counts[rp] = route_counts.get(rp, 0) + 1
            reused_count += 1
        else:
            to_llm.append(r)

    if reused_count:
        print(f"  [断点续跑] 从缓存复用已完成 {reused_count} 条，剩余待调接口 {len(to_llm)} 条...", flush=True)

    done_cnt = 0
    cache_lock = threading.Lock()
    if cache_path:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(analyze_single_review, r, sys_prompt, valid_tag_map, mode_label): r["review_id"]
            for r in to_llm
        }
        for fut in as_completed(future_map):
            res = fut.result()
            audit_map[res["audit"]["review_id"]] = res["audit"]
            telemetries.extend(res["telemetries"])
            rp = res["route_path"]
            route_counts[rp] = route_counts.get(rp, 0) + 1
            if cache_path and res["audit"].get("status") != "PARSE_OR_API_ERROR":
                with cache_lock:
                    with open(cache_path, "a", encoding="utf-8") as cf:
                        cf.write(json.dumps(res, ensure_ascii=False) + "\n")
            done_cnt += 1
            if done_cnt % 50 == 0 or done_cnt == len(to_llm):
                print(f"  [流水线进度] 已完成 {done_cnt}/{len(to_llm)} 条待审评价...", flush=True)

    wall_sec = time.perf_counter() - t0
    board = compute_decision_board(
        raw_reviews=reviews,
        audit_map=audit_map,
        taxonomy_config=taxonomy_config,
        telemetries=telemetries,
        route_counts=route_counts,
        wall_sec=wall_sec,
        skipped_count=len(reviews) - len(to_llm) - reused_count,
        mode_label=mode_label,
    )

    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(board, f, indent=2, ensure_ascii=False)

    return board


if __name__ == "__main__":
    with open("data/raw/reviews_raw.json", "r", encoding="utf-8") as f:
        all_global = json.load(f)
    print(f"开始使用三级智能级联路由处理全球多国共计 {len(all_global)} 条真实评价...", flush=True)
    full_board = run_pipeline(
        all_global,
        model="cascade_router",
        max_workers=8,
        output_path="data/processed/full_global_plaud_report.json",
        cache_path="data/processed/global_cache.jsonl",
    )
    print("大盘概览:", json.dumps(full_board["overview"], ensure_ascii=False))
    print("各国站点:", json.dumps(full_board["country_breakdown"], ensure_ascii=False))
    print("分诊明细:", json.dumps(full_board["routing_breakdown"], ensure_ascii=False))
    print("算力账单:", json.dumps(full_board["telemetry"], ensure_ascii=False))
