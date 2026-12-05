import csv
from datetime import datetime
import glob
import io
import json
import os
import streamlit as st

from src.guardrails import load_taxonomy
from src.pipeline import run_pipeline

st.set_page_config(page_title="Global VoC-to-PRD Copilot", page_icon="🧭", layout="wide")

# 兼容云端部署密钥注入（Streamlit Community Cloud Secrets 自动映射至环境变量）
try:
    for secret_key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL_MAIN", "LLM_MODEL_LIGHT"):
        if secret_key in st.secrets:
            os.environ[secret_key] = str(st.secrets[secret_key])
except Exception:
    pass

st.title("🧭 出海硬件海外差评「脱水归因」与改款立项决策台")
st.caption("防幻觉工程闭环：纯好评免检省流 → 智能级联分诊路由 → 多语种原文逐字溯源校验 → 守恒型星级拖拽精算")

MODEL_OPTIONS = {
    "⚡ 智能级联分诊路由（推荐 · 小模型初诊 + 疑难转专家）": "cascade_router",
    "🧠 DeepSeek-V3（满血旗舰全量精审）": "deepseek-ai/DeepSeek-V3",
    "🚀 Qwen2.5-7B-Instruct（轻量高速模型）": "Qwen/Qwen2.5-7B-Instruct",
}

# ==================== 左侧栏：产品与评论源配置 ====================
with st.sidebar:
    st.header("⚙️ 分析参数设置")

    config_files = sorted(glob.glob("configs/taxonomy_*.json"), key=lambda p: (0 if "plaud" in p else 1, p))
    cfg_labels = {}
    for path in config_files:
        cfg_data, _ = load_taxonomy(path)
        cfg_labels[cfg_data["product_name"]] = path

    selected_product_label = st.selectbox("1. 选择目标硬件品类模板", list(cfg_labels.keys()), index=0)
    selected_cfg_path = cfg_labels[selected_product_label]
    tax_cfg, _ = load_taxonomy(selected_cfg_path)

    with st.expander(f"查看当前模板的 {len(tax_cfg['tags'])} 个归因标签（含新物种雷达槽）"):
        for t in tax_cfg["tags"]:
            st.markdown(f"- `{t['tag_code']}`：{t['name_zh']}")

    data_mode = st.radio(
        "2. 选择评论数据源",
        ["模式 A：内置对应硬件全球多国真实评论库", "模式 B：上传自有评论表 (CSV / JSON)"],
    )

    model_label = st.selectbox("3. 选择 AI 归因路由策略", list(MODEL_OPTIONS.keys()), index=0)
    model_choice = MODEL_OPTIONS[model_label]

    PRODUCT_DATASETS = {
        "configs/taxonomy_plaud.json": ("data/raw/reviews_raw.json", "data/processed/full_global_plaud_report.json"),
        "configs/taxonomy_insta360.json": ("data/raw/insta360_reviews.json", "data/processed/insta360_pilot_100_report.json"),
    }
    raw_dataset_path, precomputed_report_path = PRODUCT_DATASETS.get(
        selected_cfg_path,
        ("data/raw/reviews_raw.json", "data/processed/full_global_plaud_report.json"),
    )

    uploaded_reviews = None
    sample_size = 30
    if data_mode.startswith("模式 A"):
        sample_size = st.slider("实时重跑抽样条数（取自当前产品全球评价池）", min_value=10, max_value=300, value=30, step=10)
    else:
        up_file = st.file_uploader("上传含评论正文 (text/review) 与星级 (rating) 的表格", type=["csv", "json"])
        if up_file is not None:
            raw_bytes = up_file.read().decode("utf-8-sig", errors="ignore")
            if up_file.name.endswith(".json"):
                raw_list = json.loads(raw_bytes)
                uploaded_reviews = [
                    {
                        "review_id": str(item.get("review_id") or f"CUSTOM_{idx:03d}"),
                        "country": str(item.get("country") or ""),
                        "rating": int(float(item["rating"])) if item.get("rating") not in (None, "") else None,
                        "date": str(item.get("date") or ""),
                        "text": str(item.get("text") or item.get("review") or ""),
                    }
                    for idx, item in enumerate(raw_list, 1)
                    if (item.get("text") or item.get("review"))
                ]
            else:
                reader = csv.DictReader(io.StringIO(raw_bytes))
                uploaded_reviews = []
                for idx, row in enumerate(reader, 1):
                    norm_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
                    r_val = norm_row.get("rating") or norm_row.get("stars") or ""
                    body = norm_row.get("text") or norm_row.get("review") or norm_row.get("body") or norm_row.get("content") or ""
                    if not body:
                        continue
                    uploaded_reviews.append({
                        "review_id": norm_row.get("review_id") or norm_row.get("id") or f"CUSTOM_{idx:03d}",
                        "country": norm_row.get("country") or "",
                        "rating": int(float(r_val)) if r_val else None,
                        "date": norm_row.get("date") or "",
                        "text": body,
                    })
            st.success(f"成功读取有效评论 {len(uploaded_reviews)} 条")

    run_btn = st.button("🚀 开始实时脱水归因分析", type="primary", use_container_width=True)

# ==================== 切换硬件胶囊时自动加载对应预热示例；点击按钮则实时调用流水线 ====================
if st.session_state.get("active_cfg_path") != selected_cfg_path:
    st.session_state["active_cfg_path"] = selected_cfg_path
    for p in (precomputed_report_path, "data/processed/demo_sample_report.json"):
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                st.session_state["board_report"] = json.load(f)
            break

if run_btn:
    if data_mode.startswith("模式 B"):
        if not uploaded_reviews:
            st.error("请先在左侧上传有效的 CSV 或 JSON 评论文件！")
            st.stop()
        batch = uploaded_reviews
    else:
        with open(raw_dataset_path, "r", encoding="utf-8") as f:
            all_raw = json.load(f)
        batch = all_raw[:sample_size]

    with st.spinner(f"正在通过「{model_label}」分析 {len(batch)} 条真实评论并逐字核验原文证据..."):
        st.session_state["board_report"] = run_pipeline(
            reviews=batch,
            config_path=selected_cfg_path,
            model=model_choice,
            output_path="data/processed/latest_ui_report.json",
        )

report = st.session_state.get("board_report")
if not report:
    st.info("请点击左侧「开始实时脱水归因分析」生成首份立项决策报告。")
    st.stop()

ov = report["overview"]
ga = report["guardrail_audit"]
tm = report["telemetry"]
rb = report.get("routing_breakdown", {})

if ga.get("parse_or_api_error_count", 0) > 0:
    st.error(f"⚠️ 注意：本批次有 {ga['parse_or_api_error_count']} 条评论因网络或接口异常未能完成解析，详情见右侧审计标签页。")

# ==================== 顶部大盘：四大商业与算力埋点指标 ====================
c1, c2, c3, c4 = st.columns(4)
c1.metric(
    "⭐ 剔除噪音后真实均分",
    f"{ov['effective_avg_rating']} ★" if ov.get("effective_avg_rating") is not None else "无星级数据",
    delta=f"{ov.get('rating_uplift_clean', 0.0):+.3f} ★（原始均分 {ov['raw_avg_rating']}★）",
)
c2.metric(
    "⚡ 纯好评免检省流率",
    f"{round(ov['skipped_pure_positive_5star'] / max(1, ov['total_reviews']) * 100, 1)}%",
    f"免调 AI 跳过 {ov['skipped_pure_positive_5star']} 条 / 共 {ov['total_reviews']} 条",
)
c3.metric(
    "🛡️ 防幻觉核验与噪音剔除",
    f"拦截 {ga['blocked_hallucination_or_tag_count']} 处 AI 幻觉",
    f"剔除 {ov['noise_excluded_count']} 条非研发噪音评价",
    delta_color="off",
)
fair_c = tm.get("commercial_fair_cost_cny", tm["total_cost_cny"])
c4.metric(
    "💰 本次算力账单与响应",
    f"实付 ¥{tm['total_cost_cny']:.4f}（公允价 ¥{fair_c:.4f}）",
    f"总耗时 {tm['wall_clock_sec']}s ｜ 首字响应 {tm['avg_ttft_sec']}s",
    delta_color="off",
)

if rb and (rb.get("tier1_light_resolved", 0) or rb.get("tier2_main_direct", 0)):
    st.caption(
        f"📊 **三级分诊路由流向**：0级免检跳过 `{rb.get('tier0_skipped_free', 0)}` 条 ｜ "
        f"1级轻量模型直接结案 `{rb.get('tier1_light_resolved', 0)}` 条 ｜ "
        f"1级疑难转专家重审 `{rb.get('tier1_escalated_to_tier2', 0)}` 条 ｜ "
        f"2级旗舰专家直审 `{rb.get('tier2_main_direct', 0)}` 条"
    )

cb = report.get("country_breakdown", [])
if len(cb) > 1:
    parts = [f"**{c['country']}** `{c['total']}`条 (均分 `{c['avg_rating']}★` · 中差评 `{c['low_star_1_to_3']}`)" for c in cb]
    st.caption("🌍 **全球多国站点覆盖**：" + " ｜ ".join(parts))

st.divider()


def render_track_items(items, empty_msg):
    if not items:
        st.info(empty_msg)
        return
    for rank, item in enumerate(items, 1):
        tier = item.get("priority_tier", "🟠 P1 重点排期")
        drag_val = item["star_drag"]
        drag_str = f"{drag_val:.4f} ★" if drag_val < 0 else "0.00 ★ (高星建议)"
        header = (
            f"TOP {rank} ｜ {tier} ｜ 【{item['department']}】 {item['name_zh']} (`{item['tag_code']}`) "
            f"—— 拖累总分：{drag_str} ｜ 提及人数：{item['mention_count']} 人（占有效评价 {item['mention_share_pct']}%）"
        )
        with st.expander(header, expanded=(rank <= 2)):
            for ev in item["evidences"]:
                star_str = f"★{ev['rating']}" if ev["rating"] is not None else "无星级"
                c_tag = ev.get("country") or ""
                prefix = f"`{c_tag}` · " if c_tag and c_tag != "N/A" else ""
                st.markdown(
                    f"- **`{ev['review_id']}`**（{prefix}{star_str} · {ev['date']}）— **{ev['summary_zh']}**  \n"
                    f"  > *\"{ev['evidence_quote']}\"*"
                )


tab_a, tab_b, tab_audit = st.tabs([
    f"⚡ 轨道 A：近期发版与运营止血池（{len(report['track_a_agile_hotfix'])} 项 · 无需开模）",
    f"🛠️ 轨道 B：下一代硬件改款立项池（{len(report['track_b_hardware_prd'])} 项 · 硬件 PRD）",
    "🔍 防幻觉审计与已剔除噪音明细",
])

with tab_a:
    st.caption("可通过 App 双周发版、固件 OTA 升级、大模型参数调优或计费售后整改快速解决，短期即可拉升商店评分。")
    render_track_items(report["track_a_agile_hotfix"], "当前批次未检出软件、固件或商业运营类痛点。")

with tab_b:
    st.caption("涉及机身物理结构、电池容量或传感器声学边界，软件升级无法根治，建议纳入下一代硬件改款 PRD 立项评估。")
    render_track_items(report["track_b_hardware_prd"], "当前批次未检出需重新开模的物理硬件痛点。")

with tab_audit:
    col_l, col_r = st.columns(2)
    with col_l:
        st.subheader("🗑️ 已剔除的非研发噪音评价（不计入分母）")
        st.json(ga["noise_excluded_details"])
    with col_r:
        st.subheader("🚨 被护栏拦截的 AI 编造引文 / 越界标签")
        st.json(ga["blocked_details"])

st.download_button(
    "📥 导出当前立项决策报告 (JSON)",
    data=json.dumps(report, indent=2, ensure_ascii=False),
    file_name="voc_prd_decision_report.json",
    mime="application/json",
)

# ==================== 底部：真实外部试用者反馈埋点 ====================
st.divider()
with st.expander("💬 外部体验官 10 秒反馈打卡（帮助产品持续迭代）"):
    with st.form("user_feedback_form", clear_on_submit=True):
        fc1, fc2 = st.columns(2)
        role = fc1.selectbox("您的角色背景", ["硬件/AI 产品经理", "跨境电商/商业化运营", "研发工程师", "招聘面试官/投资人", "其他"])
        score = fc2.slider("本决策台对定位真实改款优先级的帮助度 (1~5分)", 1, 5, 5)
        comment = st.text_input("您觉得最亮眼的地方或最想补充改进的一点：")
        submitted = st.form_submit_button("提交试用反馈")
        if submitted:
            fb_record = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "role": role,
                "score": score,
                "comment": comment.strip(),
            }
            os.makedirs("data/processed", exist_ok=True)
            with open("data/processed/user_feedback_log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(fb_record, ensure_ascii=False) + "\n")
            st.success("感谢您的真实反馈！已成功记入产品试用漏斗日志。")
