import csv
from datetime import datetime
import glob
import io
import json
import os
import random
import re
import urllib.request

import altair as alt
import pandas as pd
import streamlit as st

from src.guardrails import load_taxonomy
from src.pipeline import generate_taxonomy_from_reviews, run_pipeline

st.set_page_config(page_title="Global VoC-to-PRD Copilot", layout="wide")

# 注入极简 B2B SaaS 样式：使用半透明自适应色，兼容亮色与暗黑模式（Dark Mode）
st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; padding-bottom: 2.5rem; }
    div[data-testid="stMetric"] {
        background-color: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.22);
        padding: 14px 16px;
        border-radius: 8px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 兼容云端部署密钥与可选配置注入
try:
    for secret_key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL_MAIN", "LLM_MODEL_LIGHT", "FEEDBACK_WEBHOOK_URL", "HIDE_FEEDBACK_FORM"):
        if secret_key in st.secrets:
            os.environ[secret_key] = str(st.secrets[secret_key])
except Exception:
    pass


def _push_feishu_webhook(webhook_url, record):
    """将外部体验反馈实时推送到飞书群自定义机器人，实现云端永久留存"""
    text_body = (
        f"【VoC-to-PRD Copilot 新试用反馈】\n"
        f"时间：{record['timestamp']}\n"
        f"身份：{record['role']}\n"
        f"评分：{record['score']} / 5 分\n"
        f"建议：{record['comment'] or '（未填写文字建议）'}"
    )
    req = urllib.request.Request(
        url=webhook_url.strip(),
        data=json.dumps({"msg_type": "text", "content": {"text": text_body}}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.status == 200


def _parse_rating_value(raw_val):
    """兼容纯数字 '4' 以及 Amazon 标准格式 '4.0 out of 5 stars'"""
    if raw_val in (None, ""):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", str(raw_val))
    return int(round(float(m.group(1)))) if m else None


def _parse_uploaded_reviews(up_file):
    """统一清洗用户上传的 CSV / JSON 评论表，原生兼容 Amazon 导出表与常见多语种格式"""
    raw_bytes = up_file.read().decode("utf-8-sig", errors="ignore")
    if up_file.name.endswith(".json"):
        raw_list = json.loads(raw_bytes)
        return [
            {
                "review_id": str(item.get("review_id") or f"CUSTOM_{idx:03d}"),
                "country": str(item.get("country") or ""),
                "rating": _parse_rating_value(item.get("rating")),
                "date": str(item.get("date") or ""),
                "text": str(item.get("text") or item.get("review") or item.get("reviews") or ""),
            }
            for idx, item in enumerate(raw_list, 1)
            if (item.get("text") or item.get("review") or item.get("reviews"))
        ]

    reader = csv.DictReader(io.StringIO(raw_bytes))
    parsed = []
    for idx, row in enumerate(reader, 1):
        norm_row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        r_val = norm_row.get("rating") or norm_row.get("stars") or ""
        title = norm_row.get("review title") or norm_row.get("title") or ""
        body = (
            norm_row.get("text")
            or norm_row.get("reviews")
            or norm_row.get("review")
            or norm_row.get("body")
            or norm_row.get("content")
            or norm_row.get("comment")
            or ""
        )
        full_text = f"{title}. {body}".strip() if (title and body) else (body or title)
        if not full_text:
            continue
        parsed.append({
            "review_id": norm_row.get("review_id") or norm_row.get("id") or norm_row.get("") or f"CUSTOM_{idx:03d}",
            "country": norm_row.get("country") or "",
            "rating": _parse_rating_value(r_val),
            "date": norm_row.get("date") or "",
            "text": full_text,
        })
    return parsed


def _clean_tier_label(raw_tier):
    """剥离旧报告中残留的圆点表情，转为严谨的 P0 / P1 / P2 分级文字"""
    if "P0" in raw_tier:
        return "P0 紧急阻断"
    if "P1" in raw_tier:
        return "P1 重点排期"
    return "P2 体验打磨"


def _build_prd_brief_markdown(report, all_items):
    """将结构化归因数据确定性拼装为可直接上会的立项优先级简报（不编造任何外部细节）"""
    ov = report["overview"]
    sw_items = [x for x in all_items if x["action_type"] == "近期热修（软件/AI/运营）"][:5]
    hw_items = [x for x in all_items if x["action_type"] == "硬件改款（结构/电源/声学）"]

    lines = [
        f"# {report['product_name']} — 海外 VoC 改款立项优先级简报",
        "",
        "## 一、大盘口碑脱水结论",
        f"- 样本覆盖：{ov['total_reviews']} 条真实评价（剔除 {ov['noise_excluded_count']} 条非研发噪音，有效样本 {ov['valid_reviews_count']} 条）",
        f"- 评分水位：原始均分 **{ov['raw_avg_rating']}★** → 剔除噪音后真实均分 **{ov['effective_avg_rating']}★**（{ov.get('rating_uplift_clean', 0.0):+.3f}★）",
        "",
        "## 二、近期敏捷止血清单（App / 固件 OTA / 算法 / 运营，0 硬件开模费）",
    ]
    for idx, x in enumerate(sw_items, 1):
        top_quote = x["evidences"][0]["evidence_quote"] if x["evidences"] else ""
        lines.append(
            f"{idx}. **[{x['priority']}] {x['name_zh']}**（{x['department']}）— "
            f"拖拽总分 `{x['star_drag']:.4f}★`｜提及 `{x['mention_count']}` 人（{x['mention_share_pct']}%）\n"
            f"   - 代表原声：*\"{top_quote}\"*"
        )

    lines.extend(["", "## 三、下一代硬件改款立项输入（Gen-2 PRD 硬件结构评估）"])
    if not hw_items:
        lines.append("- 当前样本池未检出需改模的物理硬件痛点。")
    else:
        for idx, x in enumerate(hw_items, 1):
            top_quote = x["evidences"][0]["evidence_quote"] if x["evidences"] else ""
            lines.append(
                f"{idx}. **[{x['priority']}] {x['name_zh']}**（{x['department']}）— "
                f"拖拽总分 `{x['star_drag']:.4f}★`｜提及 `{x['mention_count']}` 人（{x['mention_share_pct']}%）\n"
                f"   - 代表原声：*\"{top_quote}\"*"
            )
    return "\n".join(lines)


# ==================== 左侧栏：先选数据源，再选或自动生成标签模板 ====================
MODEL_OPTIONS = {
    "智能级联路由（轻量初诊 + 疑难转专家）": "cascade_router",
    "DeepSeek-V3（全量旗舰精审）": "deepseek-ai/DeepSeek-V3",
    "Qwen2.5-7B-Instruct（轻量高速）": "Qwen/Qwen2.5-7B-Instruct",
}

TRACK_DISPLAY_MAP = {
    "Track_A_Agile_Hotfix": "近期热修（软件/AI/固件/运营）",
    "Track_B_Hardware_PRD": "硬件改款（结构/电源/声学）",
    "Excluded_Noise": "非研发噪音（剔除）",
}
TRACK_CODE_MAP = {v: k for k, v in TRACK_DISPLAY_MAP.items()}

with st.sidebar:
    st.subheader("工作台配置")

    data_mode = st.radio(
        "1. 选择评论数据源",
        ["内置多国真评价示例库", "上传自有评论表 (CSV / JSON)"],
    )

    config_files = sorted(
        glob.glob("configs/taxonomy_*.json"),
        key=lambda p: (0 if "plaud" in p else (1 if "insta360" in p else 2), p),
    )
    cfg_labels = {}
    for path in config_files:
        cfg_data, _ = load_taxonomy(path)
        cfg_labels[cfg_data["product_name"]] = path

    PRODUCT_DATASETS = {
        "configs/taxonomy_plaud.json": ("data/raw/reviews_raw.json", "data/processed/full_global_plaud_report.json"),
        "configs/taxonomy_insta360.json": ("data/raw/insta360_reviews.json", "data/processed/insta360_pilot_100_report.json"),
        "configs/taxonomy_smart_camera.json": ("data/raw/amazon_mi_camera_150_sample.csv", None),
    }

    uploaded_reviews = None
    sample_size = 30
    upload_limit = 100
    selected_cfg_path = list(cfg_labels.values())[0]
    template_mode = "使用已有预设模板"
    custom_product_hint = "未命名出海硬件"
    draft_btn = False

    if data_mode.startswith("内置"):
        selected_product_label = st.selectbox("2. 选择内置示例产品", list(cfg_labels.keys()), index=0)
        selected_cfg_path = cfg_labels[selected_product_label]
        raw_dataset_path, precomputed_report_path = PRODUCT_DATASETS.get(
            selected_cfg_path,
            ("data/raw/reviews_raw.json", "data/processed/full_global_plaud_report.json"),
        )
        sample_size = st.slider("实时重跑抽样条数", min_value=10, max_value=300, value=30, step=10)
        tax_cfg, _ = load_taxonomy(selected_cfg_path)
        with st.expander(f"查看当前模板的 {len(tax_cfg['tags'])} 个标准标签"):
            for t in tax_cfg["tags"]:
                st.markdown(f"- `{t['tag_code']}`：{t['name_zh']}")
    else:
        up_file = st.file_uploader("上传含 text/Reviews 与 Rating 的 CSV 或 JSON", type=["csv", "json"])
        if up_file is not None:
            if st.session_state.get("last_upload_name") != up_file.name:
                st.session_state["last_upload_name"] = up_file.name
                st.session_state.pop("custom_taxonomy", None)
                st.session_state.pop("custom_draft_meta", None)
            uploaded_reviews = _parse_uploaded_reviews(up_file)
            st.success(f"已读取 {len(uploaded_reviews)} 条有效评论")
            if len(uploaded_reviews) > 150:
                upload_limit = st.slider(
                    "网页端单次实时跑批上限（防超长等待）",
                    min_value=20,
                    max_value=min(300, len(uploaded_reviews)),
                    value=100,
                    step=20,
                )

        template_mode = st.radio(
            "2. 归因标签模板来源",
            ["自动从上传评论冷启动生成（推荐新品）", "套用已有预设模板"],
        )
        if template_mode.startswith("自动"):
            custom_product_hint = st.text_input("产品名称（可选）", value="自定义出海硬件")
            draft_btn = st.button("AI 抽样提炼标签草案（约 5 秒）", width="stretch")
        else:
            selected_product_label = st.selectbox("选择预设模板", list(cfg_labels.keys()), index=0)
            selected_cfg_path = cfg_labels[selected_product_label]
            tax_cfg, _ = load_taxonomy(selected_cfg_path)
            with st.expander(f"查看当前模板的 {len(tax_cfg['tags'])} 个标准标签"):
                for t in tax_cfg["tags"]:
                    st.markdown(f"- `{t['tag_code']}`：{t['name_zh']}")

    model_label = st.selectbox("3. 模型调度策略", list(MODEL_OPTIONS.keys()), index=0)
    model_choice = MODEL_OPTIONS[model_label]

    run_btn = st.button("开始脱水归因与立项排序", type="primary", width="stretch")

# ==================== 处理内置切换、冷启动草案生成与主流程运行 ====================
if data_mode.startswith("内置") and st.session_state.get("active_cfg_path") != selected_cfg_path:
    st.session_state["active_cfg_path"] = selected_cfg_path
    if precomputed_report_path and os.path.exists(precomputed_report_path):
        with open(precomputed_report_path, "r", encoding="utf-8") as f:
            st.session_state["board_report"] = json.load(f)

if draft_btn:
    if not uploaded_reviews:
        st.sidebar.error("请先上传有效的 CSV 或 JSON 评论文件，再提炼标签草案。")
    else:
        with st.spinner("正在抽样 25 条差评自动提炼专属硬件痛点标签树..."):
            drafted_tax, draft_meta = generate_taxonomy_from_reviews(
                uploaded_reviews, product_name=custom_product_hint
            )
            st.session_state["custom_taxonomy"] = drafted_tax
            st.session_state["custom_draft_meta"] = draft_meta

# 若处于「上传 + 自动冷启动」且已生成草案，则在主工作区展示可编辑的人机协同校准台
active_custom_taxonomy = None
if data_mode.startswith("上传") and template_mode.startswith("自动") and "custom_taxonomy" in st.session_state:
    ct = st.session_state["custom_taxonomy"]
    dm = st.session_state.get("custom_draft_meta", {})
    with st.expander(
        f"人机协同标签校准台：{ct['product_name']}（共 {len(ct['tags'])} 个标签 · 提炼成本 ¥{dm.get('cost_cny', 0):.4f}，可直接增删改后运行）",
        expanded=True,
    ):
        edit_df = pd.DataFrame([
            {
                "标签码": t["tag_code"],
                "中文痛点名称": t["name_zh"],
                "责任部门": t["department"],
                "处置路径": TRACK_DISPLAY_MAP.get(t["track"], "近期热修（软件/AI/固件/运营）"),
                "判定边界定义": t["definition"],
            }
            for t in ct["tags"]
        ])
        edited_df = st.data_editor(
            edit_df,
            num_rows="dynamic",
            width="stretch",
            hide_index=True,
            column_config={
                "处置路径": st.column_config.SelectboxColumn(
                    "处置路径",
                    options=list(TRACK_DISPLAY_MAP.values()),
                    required=True,
                ),
            },
        )
        rebuilt_tags = []
        for _, row in edited_df.iterrows():
            code = str(row.get("标签码") or "").strip().upper()
            if not code:
                continue
            track_code = TRACK_CODE_MAP.get(str(row.get("处置路径") or ""), "Track_A_Agile_Hotfix")
            rebuilt_tags.append({
                "tag_code": code,
                "name_zh": str(row.get("中文痛点名称") or code).strip(),
                "department": str(row.get("责任部门") or "待定组").strip(),
                "track": track_code,
                "is_noise": (track_code == "Excluded_Noise"),
                "definition": str(row.get("判定边界定义") or "").strip(),
            })
        active_custom_taxonomy = {
            "profile_id": ct.get("profile_id", "custom_generated_v1.0"),
            "product_name": ct["product_name"],
            "tags": rebuilt_tags,
        }
        st.download_button(
            "下载此专属模板配置 (.json) 供日后复用",
            data=json.dumps(active_custom_taxonomy, indent=2, ensure_ascii=False),
            file_name="taxonomy_custom.json",
            mime="application/json",
        )

if run_btn:
    if data_mode.startswith("上传"):
        if not uploaded_reviews:
            st.error("请先上传有效的 CSV 或 JSON 评论文件。")
            st.stop()
        batch = uploaded_reviews[:upload_limit] if len(uploaded_reviews) > 150 else uploaded_reviews
        if template_mode.startswith("自动"):
            if active_custom_taxonomy is None:
                with st.spinner("首次上传新品数据，正在抽样自动生成专属标签模板（约 5 秒）..."):
                    drafted_tax, draft_meta = generate_taxonomy_from_reviews(
                        batch, product_name=custom_product_hint
                    )
                    st.session_state["custom_taxonomy"] = drafted_tax
                    st.session_state["custom_draft_meta"] = draft_meta
                    active_custom_taxonomy = drafted_tax
            with st.spinner(f"正在按「{active_custom_taxonomy['product_name']}」模板处理 {len(batch)} 条评论..."):
                st.session_state["board_report"] = run_pipeline(
                    reviews=batch,
                    taxonomy_config=active_custom_taxonomy,
                    model=model_choice,
                    output_path="data/processed/latest_ui_report.json",
                )
        else:
            with st.spinner(f"正在按预设模板处理 {len(batch)} 条评论..."):
                st.session_state["board_report"] = run_pipeline(
                    reviews=batch,
                    config_path=selected_cfg_path,
                    model=model_choice,
                    output_path="data/processed/latest_ui_report.json",
                )
    else:
        if raw_dataset_path.endswith(".csv"):
            with open(raw_dataset_path, "rb") as bf:
                batch = _parse_uploaded_reviews(bf)[:sample_size]
        else:
            with open(raw_dataset_path, "r", encoding="utf-8") as f:
                all_raw = json.load(f)
            batch = all_raw[:sample_size]
        with st.spinner(f"正在处理 {len(batch)} 条评论并逐字核验原文证据..."):
            st.session_state["board_report"] = run_pipeline(
                reviews=batch,
                config_path=selected_cfg_path,
                model=model_choice,
                output_path="data/processed/latest_ui_report.json",
            )

report = st.session_state.get("board_report")
if not report:
    st.info("请在左侧点击「开始脱水归因与立项排序」。")
    st.stop()

ov = report["overview"]
ga = report["guardrail_audit"]
tm = report["telemetry"]
rb = report.get("routing_breakdown", {})
cb = report.get("country_breakdown", [])

# ==================== 顶部标题与核心定位说明 ====================
st.title("Global VoC-to-PRD Copilot")
st.markdown(
    f"**硬件出海海外原声归因与改款立项决策台** ｜ 当前分析：**{report['product_name']}** ｜ "
    f"样本 **{ov['total_reviews']}** 条 · 覆盖 **{max(1, len(cb))}** 个市场"
)
st.caption("核心价值：不只是把评论分类——而是剔除情绪噪音与虚假引文后，用数学公式量化每个痛点拉低了多少颗星，直接算出「下周软件先修谁」与「明年硬件改款立项投哪里」。")

if ga.get("parse_or_api_error_count", 0) > 0:
    st.error(f"本批次有 {ga['parse_or_api_error_count']} 条评论因接口超时未能解析，详见「可信度审计」页签。")

# ==================== 第一层：4 个核心业务与成本 KPI ====================
verified_cards = (
    sum(x["mention_count"] for x in report.get("track_a_agile_hotfix", []))
    + sum(x["mention_count"] for x in report.get("track_b_hardware_prd", []))
    + ov["noise_excluded_count"]
)
blocked_cards = ga["blocked_hallucination_or_tag_count"]
total_cards = max(1, verified_cards + blocked_cards)
verified_rate = 100.0 if blocked_cards == 0 else round(verified_cards / total_cards * 100, 1)
fair_c = tm.get("commercial_fair_cost_cny", tm["total_cost_cny"])
cost_per_1k = (fair_c / max(1, ov["total_reviews"])) * 1000

c1, c2, c3, c4 = st.columns(4)
c1.metric(
    "剔除噪音后真实评分",
    f"{ov['effective_avg_rating']} ★" if ov.get("effective_avg_rating") is not None else "无星级",
    delta=f"{ov.get('rating_uplift_clean', 0.0):+.3f} ★（原始 {ov['raw_avg_rating']}★）",
)
c2.metric(
    "纯好评免检省流率",
    f"{round(ov['skipped_pure_positive_5star'] / max(1, ov['total_reviews']) * 100, 1)}%",
    f"跳过 {ov['skipped_pure_positive_5star']} / 共 {ov['total_reviews']} 条",
)
c3.metric(
    "原文核验通过率",
    f"{verified_rate:.1f}%",
    f"拦截 {ga['blocked_hallucination_or_tag_count']} 处幻觉 · 剔除 {ov['noise_excluded_count']} 条噪音",
    delta_color="off",
)
c4.metric(
    "算力成本与响应速度",
    f"¥{tm['total_cost_cny']:.2f}（{cost_per_1k:.2f}元/千条）",
    f"公允价 ¥{fair_c:.2f} ｜ 首字 {tm['avg_ttft_sec']}s",
    delta_color="off",
)

# ==================== 整合双轨数据为统一立项视图 ====================
all_ranked = []
for item in report.get("track_a_agile_hotfix", []):
    all_ranked.append({
        **item,
        "priority": _clean_tier_label(item.get("priority_tier", "")),
        "action_type": "近期热修（软件/AI/运营）",
        "drag_abs": round(abs(item["star_drag"]), 4),
    })
for item in report.get("track_b_hardware_prd", []):
    all_ranked.append({
        **item,
        "priority": _clean_tier_label(item.get("priority_tier", "")),
        "action_type": "硬件改款（结构/电源/声学）",
        "drag_abs": round(abs(item["star_drag"]), 4),
    })
all_ranked.sort(key=lambda x: (-x["drag_abs"], -x["mention_count"]))

st.divider()

# ==================== 第二层：一图看懂结论（痛点拖拽排行图 + 市场/部门对比图） ====================
if all_ranked:
    col_chart_l, col_chart_r = st.columns([1.45, 1.0], gap="large")

    with col_chart_l:
        st.subheader("痛点星级拖拽 Top 10（先修谁收益最大？）")
        st.caption("柱长代表该痛点独立将产品总分拉低的星数（越长越紧急）；蓝色为软件/AI/运营近期热修，琥珀色为下一代硬件改款。")
        top10_df = pd.DataFrame([
            {
                "痛点": x["name_zh"],
                "拉低星数": x["drag_abs"],
                "提及人数": x["mention_count"],
                "占比(%)": x["mention_share_pct"],
                "处置路径": x["action_type"],
                "责任部门": x["department"],
                "优先级": x["priority"],
            }
            for x in all_ranked[:10]
        ])
        bar_chart = (
            alt.Chart(top10_df)
            .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
            .encode(
                x=alt.X("拉低星数:Q", title="对产品总分的负向拖拽（颗星 ★）"),
                y=alt.Y("痛点:N", sort="-x", title=None, axis=alt.Axis(labelLimit=240)),
                color=alt.Color(
                    "处置路径:N",
                    scale=alt.Scale(
                        domain=["近期热修（软件/AI/运营）", "硬件改款（结构/电源/声学）"],
                        range=["#2563eb", "#d97706"],
                    ),
                    legend=alt.Legend(orient="bottom", title=None),
                ),
                tooltip=["优先级", "痛点", "责任部门", "拉低星数", "提及人数", "占比(%)"],
            )
            .properties(height=340)
        )
        st.altair_chart(bar_chart, use_container_width=True)

    with col_chart_r:
        if len(cb) > 1:
            st.subheader("各国市场口碑对比")
            c_df = pd.DataFrame([
                {
                    "国家": c["country"],
                    "平均星级": c["avg_rating"] or 0.0,
                    "样本量": c["total"],
                    "中差评数": c["low_star_1_to_3"],
                    "差评占比(%)": round(c["low_star_1_to_3"] / max(1, c["total"]) * 100, 1),
                }
                for c in cb
            ])
            if len(c_df) > 15:
                st.caption(f"共覆盖 {len(c_df)} 个国家，图表聚焦样本最主要且评分偏低的 Top 15 预警市场。")
                chart_df = c_df.sort_values(["平均星级", "样本量"], ascending=[True, False]).head(15)
            else:
                st.caption("按真实均分从低到高排序，快速定位急需本地化攻坚的海外市场。")
                chart_df = c_df
            c_chart = (
                alt.Chart(chart_df)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    x=alt.X("平均星级:Q", scale=alt.Scale(domain=[0, 5]), title="市场平均评分（满分 5★）"),
                    y=alt.Y("国家:N", sort="x", title=None),
                    color=alt.condition(
                        alt.datum["平均星级"] < 3.8,
                        alt.value("#dc2626"),
                        alt.value("#0f766e"),
                    ),
                    tooltip=["国家", "平均星级", "样本量", "中差评数", "差评占比(%)"],
                )
                .properties(height=340)
            )
            st.altair_chart(c_chart, use_container_width=True)
            if len(c_df) > 15:
                with st.expander(f"查看全部 {len(c_df)} 个国家站点完整评分表"):
                    st.dataframe(c_df.sort_values("平均星级"), width="stretch", hide_index=True)
        else:
            st.subheader("各研发部门扣星责任分布")
            st.caption("汇总各研发与运营团队对总分拉低的责任占比。")
            dept_map = {}
            for x in all_ranked:
                dept_map[x["department"]] = round(dept_map.get(x["department"], 0.0) + x["drag_abs"], 4)
            d_df = pd.DataFrame([{"责任部门": k, "累计拉低星数": v} for k, v in dept_map.items()])
            d_chart = (
                alt.Chart(d_df)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color="#2563eb")
                .encode(
                    x=alt.X("累计拉低星数:Q", title="累计拉低星数（★）"),
                    y=alt.Y("责任部门:N", sort="-x", title=None),
                    tooltip=["责任部门", "累计拉低星数"],
                )
                .properties(height=340)
            )
            st.altair_chart(d_chart, use_container_width=True)

    # ==================== 月度痛点爆发趋势图（版本拐点定位） ====================
    trend_rows = []
    for x in all_ranked:
        for ev in x.get("evidences", []):
            ym = (ev.get("date") or "")[:7]
            if len(ym) == 7 and ym[4] == "-":
                trend_rows.append({"月份": ym, "痛点": x["name_zh"], "tag_code": x["tag_code"]})

    if trend_rows:
        st.subheader("月度痛点爆发趋势（版本异常拐点追踪）")
        trend_raw_df = pd.DataFrame(trend_rows)
        all_months = sorted(trend_raw_df["月份"].unique())[-12:]
        default_tags = [x["name_zh"] for x in all_ranked[:5]]
        all_tag_names = [x["name_zh"] for x in all_ranked]
        selected_trend_tags = st.multiselect(
            "选择要追踪月度走势的痛点（默认展示星级拖拽 Top 5）",
            options=all_tag_names,
            default=default_tags,
        )
        if selected_trend_tags:
            sub_df = trend_raw_df[
                trend_raw_df["月份"].isin(all_months) & trend_raw_df["痛点"].isin(selected_trend_tags)
            ]
            agg_df = sub_df.groupby(["月份", "痛点"]).size().reset_index(name="提及次数")
            # 补齐无反馈月份为 0，保证折线连续不跳断
            full_idx = pd.MultiIndex.from_product([all_months, selected_trend_tags], names=["月份", "痛点"])
            agg_df = agg_df.set_index(["月份", "痛点"]).reindex(full_idx, fill_value=0).reset_index()

            line_chart = (
                alt.Chart(agg_df)
                .mark_line(point=True, strokeWidth=2.4)
                .encode(
                    x=alt.X("月份:O", title="评价月份（注：当月若未满整月，末尾数值偏低属正常截断）"),
                    y=alt.Y("提及次数:Q", title="月度提及人次"),
                    color=alt.Color("痛点:N", legend=alt.Legend(orient="bottom", title=None, columns=3)),
                    tooltip=["月份", "痛点", "提及次数"],
                )
                .properties(height=280)
            )
            st.altair_chart(line_chart, use_container_width=True)

# ==================== 第三层：立项决策表 + 原声核验 + PRD 简报 ====================
tab_matrix, tab_prd, tab_audit = st.tabs([
    "立项优先级清单与原声核验",
    "一键生成 PRD 立项简报",
    "可信度审计与路由明细",
])

with tab_matrix:
    filter_choice = st.radio(
        "按修复路径筛选",
        ["全部痛点", "近期热修（软件/AI/运营，无需开模）", "硬件改款（需结构/模具/声学立项）"],
        horizontal=True,
    )
    if filter_choice.startswith("近期"):
        filtered = [x for x in all_ranked if x["action_type"].startswith("近期")]
    elif filter_choice.startswith("硬件"):
        filtered = [x for x in all_ranked if x["action_type"].startswith("硬件")]
    else:
        filtered = all_ranked

    if not filtered:
        st.info("当前筛选条件下暂无痛点数据。")
    else:
        table_df = pd.DataFrame([
            {
                "优先级": x["priority"],
                "处置路径": x["action_type"],
                "责任部门": x["department"],
                "归因痛点": x["name_zh"],
                "拖累总分(★)": x["star_drag"],
                "提及人数": x["mention_count"],
                "有效占比(%)": x["mention_share_pct"],
            }
            for x in filtered
        ])
        st.dataframe(table_df, width="stretch", hide_index=True)

        st.markdown("#### 原文证据抽检（100% 经过文字骨架核验）")
        options_map = {
            f"[{x['priority']}] {x['name_zh']}（{x['mention_count']} 人 · {x['star_drag']:.4f}★）": x
            for x in filtered
        }
        chosen_label = st.selectbox("选择任意痛点，查看底层真实买家原话", list(options_map.keys()))
        chosen_item = options_map[chosen_label]

        ev_list = chosen_item["evidences"]
        max_show = st.slider("展示原声条数", 3, min(30, max(3, len(ev_list))), min(8, len(ev_list))) if len(ev_list) > 3 else len(ev_list)
        for ev in ev_list[:max_show]:
            star_str = f"{ev['rating']}★" if ev["rating"] is not None else "无星级"
            c_tag = ev.get("country") or ""
            loc = f"{c_tag} · " if c_tag and c_tag != "N/A" else ""
            st.markdown(
                f"- **`{ev['review_id']}`**（{loc}{star_str} · {ev['date']}）**{ev['summary_zh']}**  \n"
                f"  > *\"{ev['evidence_quote']}\"*"
            )

with tab_prd:
    st.caption("以下简报完全基于上方确定性归因与星级拖拽统计生成，可直接复制粘入飞书/Notion 立项文档。")
    prd_md = _build_prd_brief_markdown(report, all_ranked)
    st.markdown(prd_md)
    dl1, dl2 = st.columns(2)
    dl1.download_button(
        "下载立项简报 (.md)",
        data=prd_md,
        file_name="voc_prd_brief.md",
        mime="text/markdown",
        width="stretch",
    )
    dl2.download_button(
        "下载完整结构化数据 (.json)",
        data=json.dumps(report, indent=2, ensure_ascii=False),
        file_name="voc_prd_decision_report.json",
        mime="application/json",
        width="stretch",
    )

with tab_audit:
    st.markdown("#### 0. 生产批次无真值质控雷达（无需标准答案即可预警）")
    other_cnt = sum(x["mention_count"] for x in all_ranked if x["tag_code"] == "OTHER_Emerging_Issue")
    other_pct = round(other_cnt / max(1, ov["valid_reviews_count"]) * 100, 1)
    t1_total = rb.get("tier1_light_resolved", 0) + rb.get("tier1_escalated_to_tier2", 0)
    esc_pct = round(rb.get("tier1_escalated_to_tier2", 0) / max(1, t1_total) * 100, 1) if t1_total else 0.0

    h1, h2, h3 = st.columns(3)
    h1.metric("未归类溢出率 (OTHER 槽)", f"{other_pct}%", f"命中 {other_cnt} 条（健康红线 <= 10%）", delta_color="off")
    h2.metric("小模型异常转诊率", f"{esc_pct}%" if t1_total else "未走级联初诊", f"转专家 {rb.get('tier1_escalated_to_tier2', 0)} / 初诊 {t1_total} 条" if t1_total else "全量直审模式", delta_color="off")
    h3.metric("零幻觉 & 零丢包审计", f"{verified_rate:.1f}%", f"幻觉 {blocked_cards} ｜ 异常 {ga.get('parse_or_api_error_count', 0)}", delta_color="off")

    alerts = []
    if other_pct > 10.0:
        alerts.append(f"未归类溢出率达 {other_pct}%（超过 10% 警戒线），说明上传数据的部分主流痛点尚未被当前标签覆盖，建议扩充标签后再跑。")
    if t1_total >= 10 and esc_pct > 35.0:
        alerts.append(f"小模型异常转诊率达 {esc_pct}%（超过 35%），说明本批短评含大量反讽或复杂行业黑话，建议直接切至「DeepSeek-V3 全量旗舰精审」。")
    if blocked_cards > 0 or ga.get("parse_or_api_error_count", 0) > 0:
        alerts.append("本批次存在被护栏拦截的幻觉引文或接口超时异常，请核对下方明细表。")
    if alerts:
        for msg in alerts:
            st.warning(msg)
    else:
        st.success("生产质控绿灯：当前标签模板覆盖度良好、引文 100% 真实可溯源、模型转诊率处于健康区间。")

    st.markdown("#### 1. 模型调度与耗时成本明细")
    if rb and rb.get("single_model_direct", 0) > 0:
        r1, r2, r3, r4 = st.columns(4)
        r1.metric("0级 纯好评跳过", f"{rb.get('tier0_skipped_free', 0)} 条")
        r2.metric("单模型直审处理", f"{rb.get('single_model_direct', 0)} 条")
        r3.metric("总耗时 / 平均首字", f"{tm.get('wall_clock_sec', 0)}s / {tm.get('avg_ttft_sec', 0)}s")
        r4.metric("实付 / 公允成本", f"¥{tm.get('total_cost_cny', 0):.3f} / ¥{fair_c:.3f}")
    elif rb:
        r1, r2, r3, r4 = st.columns(4)
        r1.metric("0级 纯好评跳过", f"{rb.get('tier0_skipped_free', 0)} 条")
        r2.metric("1级 轻量模型结案", f"{rb.get('tier1_light_resolved', 0)} 条")
        r3.metric("1级 疑难转专家", f"{rb.get('tier1_escalated_to_tier2', 0)} 条")
        r4.metric("2级 旗舰直审", f"{rb.get('tier2_main_direct', 0)} 条")
    else:
        st.info("当前报告未包含分诊路由明细。")

    st.markdown("#### 2. 防幻觉护栏拦截记录（文字骨架核验）")
    blocked_list = ga.get("blocked_details", [])
    if blocked_list:
        blocked_df = pd.DataFrame([
            {
                "评论 ID": b.get("review_id", ""),
                "拦截原因": b.get("reason", ""),
                "问题标签": b.get("tag_code", ""),
                "被拦截的伪造/越界引文": b.get("evidence_quote", "") or str(b.get("detail", "")),
            }
            for b in blocked_list
        ])
        st.dataframe(blocked_df, width="stretch", hide_index=True)
    else:
        st.success("本批次所有 AI 引文均 100% 通过原文文字骨架核验，未出现编造或越界标签（拦截数为 0）。")

    parse_errs = ga.get("parse_error_details", [])
    if parse_errs:
        st.markdown("#### 3. 接口超时或解析异常记录（已触发优雅降级隔离）")
        err_df = pd.DataFrame([
            {"评论 ID": e.get("review_id", ""), "异常详情": e.get("detail", "")}
            for e in parse_errs
        ])
        st.dataframe(err_df, width="stretch", hide_index=True)

    st.markdown("#### 4. 已剔除的非研发噪音评价（不计入研发痛点分母）")
    noise_label_map = {
        "NOISE_Pure_Emotion": "纯情绪宣泄（无定位事实）",
        "NOISE_Non_Product_Issue": "非产品/物流/路人误评",
    }
    noise_rows = [
        {
            "评论 ID": n["review_id"],
            "星级": f"{n['rating']}★" if n.get("rating") is not None else "无星级",
            "噪音归类": noise_label_map.get(
                n["issues"][0]["tag_code"] if n.get("issues") else "",
                n["issues"][0]["tag_code"] if n.get("issues") else "噪音",
            ),
            "原话内容": (n["issues"][0]["evidence_quote"] if n.get("issues") else "")[:180],
        }
        for n in ga.get("noise_excluded_details", [])
    ]
    if noise_rows:
        st.dataframe(pd.DataFrame(noise_rows), width="stretch", hide_index=True)
    else:
        st.info("本批次未检出需剔除的非研发噪音评价。")

    st.markdown("#### 5. 2 分钟人工抽检质控台（面向未知新上传数据的真实准确率摸底）")
    st.caption("当上传全新产品评论无标准答案时，随机抽取 15 条结果快速核对原文；取消勾选误判条目即可即时算出本批次抽检准确率。")

    # 将按标签聚合的证据还原为按 review_id 聚合的独立样本池
    review_audit_pool = {}
    for x in all_ranked:
        for ev in x.get("evidences", []):
            rid = ev["review_id"]
            entry = review_audit_pool.setdefault(rid, {
                "评论 ID": rid,
                "星级": f"{ev['rating']}★" if ev.get("rating") is not None else "无星级",
                "tags": [],
                "quotes": [],
            })
            if x["name_zh"] not in entry["tags"]:
                entry["tags"].append(x["name_zh"])
            entry["quotes"].append(f"[{ev['summary_zh']}] {ev['evidence_quote']}")
    for n in ga.get("noise_excluded_details", []):
        rid = n["review_id"]
        iss = n["issues"][0] if n.get("issues") else {}
        review_audit_pool[rid] = {
            "评论 ID": rid,
            "星级": f"{n['rating']}★" if n.get("rating") is not None else "无星级",
            "tags": [noise_label_map.get(iss.get("tag_code", ""), "非研发噪音")],
            "quotes": [iss.get("evidence_quote", "")],
        }

    pool_list = list(review_audit_pool.values())
    if pool_list:
        if "qa_seed" not in st.session_state:
            st.session_state["qa_seed"] = 42
        if st.button("换一批随机抽检 (最多 15 条)"):
            st.session_state["qa_seed"] += 1

        rng = random.Random(st.session_state["qa_seed"])
        sampled_qa = rng.sample(pool_list, min(15, len(pool_list)))
        qa_df = pd.DataFrame([
            {
                "评论 ID": it["评论 ID"],
                "星级": it["星级"],
                "AI 归因标签": " + ".join(it["tags"]),
                "中文归因与原文证据": " ｜ ".join(it["quotes"])[:240],
                "人工核对准确": True,
            }
            for it in sampled_qa
        ])
        edited_qa = st.data_editor(
            qa_df,
            key=f"qa_editor_{st.session_state['qa_seed']}_{len(pool_list)}",
            width="stretch",
            hide_index=True,
            disabled=["评论 ID", "星级", "AI 归因标签", "中文归因与原文证据"],
        )
        pass_cnt = int(edited_qa["人工核对准确"].sum())
        st.info(f"当前抽检样本准确率：**{pass_cnt} / {len(edited_qa)}（{round(pass_cnt / len(edited_qa) * 100, 1)}%）** — 请逐条核对原文后取消勾选误标行以获取真实抽检分。")
    else:
        st.info("当前批次暂无可供抽检的非纯好评结果。")

# ==================== 底部：体验反馈收集（支持飞书 Webhook 永久推送 & 一键隐藏） ====================
hide_feedback = os.environ.get("HIDE_FEEDBACK_FORM", "false").strip().lower() in ("1", "true", "yes")
if not hide_feedback:
    st.divider()
    with st.expander("外部体验官反馈收集（10 秒打卡）"):
        with st.form("user_feedback_form", clear_on_submit=True):
            fc1, fc2 = st.columns(2)
            role = fc1.selectbox("您的角色背景", ["硬件/AI 产品经理", "跨境电商/商业化运营", "研发工程师", "招聘面试官/投资人", "其他"])
            score = fc2.slider("该决策台对改款立项的帮助度 (1~5分)", 1, 5, 5)
            comment = st.text_input("最直观的感受或最需要改进的一点：")
            if st.form_submit_button("提交反馈"):
                fb_record = {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "role": role,
                    "score": score,
                    "comment": comment.strip(),
                }
                os.makedirs("data/processed", exist_ok=True)
                with open("data/processed/user_feedback_log.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(fb_record, ensure_ascii=False) + "\n")

                webhook_url = os.environ.get("FEEDBACK_WEBHOOK_URL", "").strip()
                if webhook_url:
                    try:
                        _push_feishu_webhook(webhook_url, fb_record)
                        st.success("反馈已实时推送至产品经理飞书并永久留存，感谢您的体验！")
                    except Exception as e:
                        st.warning(f"本地已记录，但飞书推送异常：{e}")
                else:
                    st.success("感谢您的真实反馈，已记录（如需云端永久推送，请在 Secrets 配置 FEEDBACK_WEBHOOK_URL）。")
