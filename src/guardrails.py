import json
import re
import unicodedata

# 工位 1 转折与诉求探测词表（仅用于满分 5 星评价的“带刺建议”捞回，覆盖英/西/法/德/葡高频转折与遗憾词）
CONTRAST_CUE_RE = re.compile(
    r"\b(but|however|wish|though|although|except|issue|issues|problem|problems|"
    r"bug|bugs|lack|lacks|missing|need|needs|hope|improve|annoy|annoying|"
    r"slow|expensive|price|cost|downside|complaint|cons|unfortunately|flaw|"
    r"pero|aunque|falta|sin embargo|mais|cependant|dommage|sauf|manque|trop|"
    r"aber|jedoch|leider|schade|fehlt|porem)\b",
    re.IGNORECASE,
)


def load_taxonomy(config_path="configs/taxonomy_plaud.json"):
    """从外部 JSON 胶囊动态加载品类标签白名单（换硬件产品只需换此文件，代码零修改）"""
    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)
    tag_map = {item["tag_code"]: item for item in config["tags"]}
    return config, tag_map


def _has_non_latin_script(text):
    """检测是否包含俄语、韩语、日语、中文、阿语等非拉丁文字（排除常见标点与 Emoji）"""
    allowed_punct = set("’‘‛“”„«»—–…•™®©")
    for ch in text:
        code = ord(ch)
        if code <= 0x024F or ch in allowed_punct:
            continue
        if 0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF or 0xFE00 <= code <= 0xFE0F:
            continue
        return True
    return False


def should_send_to_llm(review):
    """
    前置省钱初筛闸门：
    - 1~4 星（任何扣星评价）及无星级评价：100% 放行，任何语种均零漏检；
    - 满分 5 星评价：若含非拉丁文字或含英/欧语转折诉求词则放行，其余纯夸奖免检跳过。
    """
    rating = review.get("rating")
    if rating is None or int(rating) < 5:
        return True
    text = review.get("text", "")
    if _has_non_latin_script(text) or CONTRAST_CUE_RE.search(text):
        return True
    return False


def normalize_for_match(text):
    """
    全球全语种文字骨架提取法（Universal Unicode Skeleton）：
    NFKC + casefold 大小写折叠后，仅保留全球所有语种的「文字字母(L*) + 音标附加符(M*) + 数字(N*)」连续序列。
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in folded if unicodedata.category(ch)[0] in ("L", "M", "N"))


def _semantic_weight(skel_text):
    """计算跨语种信息密度权重：1 个中日韩表意/音节字计 3 权重，1 个拼音字母/数字计 1 权重"""
    w = 0
    for ch in skel_text:
        code = ord(ch)
        if (0x3040 <= code <= 0x30FF) or (0x3400 <= code <= 0x9FFF) or (0xAC00 <= code <= 0xD7AF):
            w += 3
        else:
            w += 1
    return w


def is_valid_verbatim_quote(quote, raw_text):
    """
    防幻觉原句核验器（v1.0 跨语种信息密度 + 自然句边界有序核验）：
    1. 快速通道：整段引文骨架在原文骨架中连续匹配，且满足最小有效权重；
    2. 自然分句通道：严禁含省略号 ... 半句删词拼接；仅允许按自然句末标点切分的多完整句，
       要求每一分句独立满足 >=10 信息密度权重（英文>=10字母 或 中日韩>=4字），且严格按原文先后顺序连续命中。
    """
    norm_raw = normalize_for_match(raw_text)
    norm_quote = normalize_for_match(quote)
    if not norm_raw or not norm_quote:
        return False

    min_w = min(4, _semantic_weight(norm_raw))
    if _semantic_weight(norm_quote) >= min_w and norm_quote in norm_raw:
        return True

    # 若未通过整段连续匹配且含省略号，必属半句删词拼凑，直接拦截
    if "..." in quote or "…" in quote:
        return False

    clauses = [c.strip() for c in re.split(r"[.!?;。！？；\n]+", quote) if c.strip()]
    if len(clauses) < 2:
        return False

    cursor = 0
    for clause in clauses:
        skel = normalize_for_match(clause)
        if _semantic_weight(skel) < 10:
            return False  # 拦截单字/短词断章取义（如拆出 'not' 或 'good'）
        pos = norm_raw.find(skel, cursor)
        if pos == -1:
            return False
        cursor = pos + len(skel)
    return True


def verify_llm_output(raw_review, llm_json, valid_tag_map):
    """
    铁面查户口防幻觉护栏：
    执行三道安检门（户口核对 → 动态白名单核对 → 全语种原句核验），并完成同评论同标签去重合并。
    """
    expected_id = raw_review["review_id"]
    raw_text = raw_review.get("text", "")

    if not isinstance(llm_json, dict):
        return {
            "review_id": expected_id,
            "status": "ID_OR_SCHEMA_MISMATCH",
            "verified_issues": [],
            "blocked_issues": [{"reason": "ID_OR_SCHEMA_MISMATCH", "raw": llm_json}],
        }

    returned_id = str(llm_json.get("review_id") or expected_id).strip()
    if returned_id.upper() != expected_id.upper():
        return {
            "review_id": expected_id,
            "status": "ID_OR_SCHEMA_MISMATCH",
            "verified_issues": [],
            "blocked_issues": [{"reason": "ID_OR_SCHEMA_MISMATCH", "returned_id": returned_id}],
        }

    raw_issues = llm_json.get("issues", [])
    if not isinstance(raw_issues, list):
        raw_issues = []

    verified_by_tag = {}
    blocked_issues = []

    for item in raw_issues:
        if not isinstance(item, dict):
            blocked_issues.append({"reason": "MALFORMED_ITEM", "item": item})
            continue

        tag = (item.get("tag_code") or "").strip()
        quote = (item.get("evidence_quote") or "").strip()
        summary_zh = (item.get("summary_zh") or "").strip()

        if tag not in valid_tag_map:
            blocked_issues.append({"reason": "INVALID_TAG_BLOCKED", "tag_code": tag, "evidence_quote": quote})
            continue

        if not is_valid_verbatim_quote(quote, raw_text):
            blocked_issues.append({"reason": "HALLUCINATION_BLOCKED", "tag_code": tag, "evidence_quote": quote})
            continue

        if tag not in verified_by_tag:
            verified_by_tag[tag] = {
                "tag_code": tag,
                "is_noise": valid_tag_map[tag]["is_noise"],
                "evidence_quote": quote,
                "summary_zh": summary_zh,
            }
        else:
            if quote not in verified_by_tag[tag]["evidence_quote"]:
                verified_by_tag[tag]["evidence_quote"] += f" / {quote}"

    verified_list = list(verified_by_tag.values())
    has_real_issue = any(not x["is_noise"] for x in verified_list)
    if has_real_issue:
        verified_list = [x for x in verified_list if not x["is_noise"]]

    if verified_list:
        status = "NOISE_ONLY" if all(x["is_noise"] for x in verified_list) else "VERIFIED_ISSUES"
    elif llm_json.get("is_pure_positive") and not blocked_issues:
        status = "PURE_POSITIVE"
    elif blocked_issues:
        status = "ALL_ISSUES_BLOCKED"
    else:
        status = "PURE_POSITIVE"

    return {
        "review_id": expected_id,
        "status": status,
        "verified_issues": verified_list,
        "blocked_issues": blocked_issues,
    }


if __name__ == "__main__":
    assert is_valid_verbatim_quote("Device falls off. The Pin falls off.", "Device falls off. Money down the drain. The Pin falls off.")
    assert is_valid_verbatim_quote("磁吸老掉。根本没法用。", "磁吸老掉。白瞎一千块钱。根本没法用。")
    assert not is_valid_verbatim_quote("Wanted to love this... Sending it back", "Wanted to love this. Clunky. Sending it back.")
    assert not is_valid_verbatim_quote("It is good. Awful.", "It is not good. Awful.")
    assert not is_valid_verbatim_quote("not. good.", "It is not very good.")
    assert not is_valid_verbatim_quote("The battery cannot be charged anymore.", "My device no longer supports a charge either.")
    print("[v1.0 护栏全场景单元测试] 英文/中文自然分句放行 & 省略号拼凑/否定词篡改拦截 100% 通过！")
