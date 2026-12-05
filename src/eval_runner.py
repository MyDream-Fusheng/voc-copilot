from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import sys
import time

try:
    from src.guardrails import load_taxonomy, should_send_to_llm
    from src.llm_client import load_local_env
    from src.pipeline import analyze_single_review, build_system_prompt
except ImportError:
    from guardrails import load_taxonomy, should_send_to_llm
    from llm_client import load_local_env
    from pipeline import analyze_single_review, build_system_prompt


def _calc_metrics(items, predictions):
    tp_total, fp_total, fn_total, em_count = 0, 0, 0, 0
    for item in items:
        gold_set = set(item["expected_tags"])
        pred_set = set(predictions[item["review_id"]]["pred_tags"])
        tp_total += len(gold_set & pred_set)
        fp_total += len(pred_set - gold_set)
        fn_total += len(gold_set - pred_set)
        if gold_set == pred_set:
            em_count += 1
    p = tp_total / max(1, tp_total + fp_total) * 100
    r = tp_total / max(1, tp_total + fn_total) * 100
    f1 = 2 * p * r / max(1e-9, p + r)
    return {
        "n": len(items),
        "exact_match_count": em_count,
        "exact_match_pct": round(em_count / max(1, len(items)) * 100, 2),
        "precision_pct": round(p, 2),
        "recall_pct": round(r, 2),
        "f1_pct": round(f1, 2),
        "tp": tp_total,
        "fp_over_tagged": fp_total,
        "fn_missed": fn_total,
    }


def evaluate_golden_set(
    version_name="v1.0_final",
    golden_path="data/eval/golden_eval.json",
    config_path="configs/taxonomy_plaud.json",
    model=None,
    custom_sys_prompt=None,
    max_workers=4,
):
    load_local_env()
    with open(golden_path, "r", encoding="utf-8") as f:
        golden_items = json.load(f)

    taxonomy_config, valid_tag_map = load_taxonomy(config_path)
    sys_prompt = custom_sys_prompt or build_system_prompt(taxonomy_config)
    mode_label = model or os.environ.get("LLM_MODEL_MAIN", "deepseek-ai/DeepSeek-V3")

    t0 = time.perf_counter()
    predictions = {}
    telemetries = []
    route_counts = {}
    to_llm = []

    for item in golden_items:
        if should_send_to_llm(item):
            to_llm.append(item)
        else:
            route_counts["tier0_skipped_free"] = route_counts.get("tier0_skipped_free", 0) + 1
            predictions[item["review_id"]] = {
                "pred_tags": [],
                "verified_issues": [],
                "blocked_issues": [],
                "error": None,
            }

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = {
            pool.submit(analyze_single_review, r, sys_prompt, valid_tag_map, mode_label): r["review_id"]
            for r in to_llm
        }
        for fut in as_completed(futs):
            rid = futs[fut]
            out = fut.result()
            audit = out["audit"]
            predictions[rid] = {
                "pred_tags": sorted({x["tag_code"] for x in audit["verified_issues"]}),
                "verified_issues": audit["verified_issues"],
                "blocked_issues": audit["blocked_issues"],
                "error": out["error"],
                "route_path": out["route_path"],
            }
            telemetries.extend(out["telemetries"])
            rp = out["route_path"]
            route_counts[rp] = route_counts.get(rp, 0) + 1

    wall_sec = round(time.perf_counter() - t0, 2)
    blocked_total = sum(len(predictions[it["review_id"]]["blocked_issues"]) for it in golden_items)
    api_err_total = sum(1 for it in golden_items if predictions[it["review_id"]].get("error"))

    all_m = _calc_metrics(golden_items, predictions)
    dev_m = _calc_metrics([x for x in golden_items if x.get("split") == "dev"], predictions)
    test_m = _calc_metrics([x for x in golden_items if x.get("split") == "test"], predictions)

    bad_cases = []
    for item in golden_items:
        rid = item["review_id"]
        gold_set = set(item["expected_tags"])
        res = predictions[rid]
        pred_set = set(res["pred_tags"])
        if gold_set != pred_set:
            bad_cases.append({
                "review_id": rid,
                "split": item.get("split", "dev"),
                "route_path": res.get("route_path"),
                "rating": item["rating"],
                "expected_tags": sorted(gold_set),
                "predicted_tags": sorted(pred_set),
                "missing_tags_fn": sorted(gold_set - pred_set),
                "extra_tags_fp": sorted(pred_set - gold_set),
                "human_rationale": item["human_rationale"],
                "ai_evidences": res["verified_issues"],
                "blocked_issues": res["blocked_issues"],
                "api_error": res.get("error"),
                "text": item["text"],
            })

    summary = {
        "version": version_name,
        "model": mode_label,
        "overall_80": all_m,
        "dev_50": dev_m,
        "test_30_holdout": test_m,
        "routing_breakdown": route_counts,
        "guardrail_blocked_count": blocked_total,
        "api_error_count": api_err_total,
        "wall_clock_sec": wall_sec,
        "total_cost_cny": round(sum(m["cost_cny"] for m in telemetries), 5),
        "commercial_fair_cost_cny": round(sum(m.get("fair_cost_cny", m["cost_cny"]) for m in telemetries), 5),
        "bad_case_count": len(bad_cases),
    }

    out_file = f"data/eval/eval_result_{version_name}.json"
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "bad_cases": bad_cases}, f, indent=2, ensure_ascii=False)

    print(f"=== [{version_name}] 80 题黄金考卷批阅完成 ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary, bad_cases


if __name__ == "__main__":
    ver = sys.argv[1] if len(sys.argv) > 1 else "v1.0_cascade"
    mdl = sys.argv[2] if len(sys.argv) > 2 else "cascade_router"
    evaluate_golden_set(version_name=ver, model=mdl)
