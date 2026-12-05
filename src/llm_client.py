import json
import os
import re
import time
import urllib.error
import urllib.request

# 硅基流动实付挂牌价 vs 行业无补贴公允商业采购价（单位：人民币 元 / 每百万 Token）
MODEL_PRICING_CNY_PER_1M = {
    "Qwen/Qwen2.5-7B-Instruct": {"input": 0.0, "output": 0.0, "fair_input": 0.3, "fair_output": 0.6},
    "deepseek-ai/DeepSeek-V3": {"input": 2.0, "output": 8.0, "fair_input": 2.0, "fair_output": 8.0},
}


def load_local_env(env_path=".env"):
    """工位准备：从本地 .env 保险箱读取配置，绝不在代码里硬编码密钥"""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def call_llm_json(system_prompt, user_prompt, model=None, temperature=0.0, max_retries=6):
    """
    核心收发报机：发送 HTTP POST 请求调用大模型，锁死 JSON 输出与低温度，
    内置指数退避重试（Exponential Backoff，自动消化平台 HTTP 429 并发限流），记录 TTFT 与人民币账单。
    """
    load_local_env()
    api_key = os.environ.get("LLM_API_KEY", "")
    base_url = os.environ.get("LLM_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    target_model = model or os.environ.get("LLM_MODEL_MAIN", "deepseek-ai/DeepSeek-V3")

    if not api_key or "在这里" in api_key:
        raise ValueError("未检测到有效 API Key，请先检查本地 .env 文件！")

    payload = {
        "model": target_model,
        "temperature": temperature,
        "max_tokens": 1024,
        "response_format": {"type": "json_object"},
        "stream": True,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(
                url=f"{base_url}/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "voc-copilot/0.1",
                },
                method="POST",
            )

            t_start = time.perf_counter()
            ttft_sec = None
            chunks = []
            usage = {}

            # 拆读流式回执：第一个有效字符落地瞬间记为 TTFT，尾包提取官方电表读数 usage
            with urllib.request.urlopen(req, timeout=45) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    packet = json.loads(data_str)
                    if packet.get("usage"):
                        usage = packet["usage"]
                    choices = packet.get("choices", [])
                    if choices:
                        piece = choices[0].get("delta", {}).get("content") or ""
                        if piece:
                            if ttft_sec is None:
                                ttft_sec = round(time.perf_counter() - t_start, 3)
                            chunks.append(piece)

            total_latency_sec = round(time.perf_counter() - t_start, 3)
            if ttft_sec is None:
                ttft_sec = total_latency_sec

            full_text = "".join(chunks).strip()
            full_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", full_text).strip()
            parsed_json = json.loads(full_text)

            in_tokens = int(usage.get("prompt_tokens", 0))
            out_tokens = int(usage.get("completion_tokens", 0))
            rates = MODEL_PRICING_CNY_PER_1M.get(
                target_model, {"input": 2.0, "output": 8.0, "fair_input": 2.0, "fair_output": 8.0}
            )
            cost_cny = (in_tokens * rates["input"] + out_tokens * rates["output"]) / 1_000_000
            fair_cost_cny = (in_tokens * rates["fair_input"] + out_tokens * rates["fair_output"]) / 1_000_000

            telemetry = {
                "model": target_model,
                "ttft_sec": ttft_sec,
                "latency_sec": total_latency_sec,
                "prompt_tokens": in_tokens,
                "completion_tokens": out_tokens,
                "cost_cny": round(cost_cny, 6),
                "fair_cost_cny": round(fair_cost_cny, 6),
                "retries": attempt,
            }
            return parsed_json, telemetry
        except Exception as e:
            last_error = e
            if "nodename nor servname" in str(e):
                raise  # 离线无网环境立即快速返回，不空等重试
            if attempt < max_retries:
                wait_s = 4.0 * (attempt + 1) if "429" in str(e) else 1.5 * (attempt + 1)
                time.sleep(wait_s)  # 遇 HTTP 429 每分钟频率限流时阶梯退避等待令牌桶恢复
    raise last_error


if __name__ == "__main__":
    test_sys = (
        "你是硬件差评归因审计员。请严格输出 JSON 对象，包含 review_id, is_pure_positive(布尔值), "
        "issues(数组，每项含 tag_code, evidence_quote, summary_zh)。"
        "可选 tag_code 仅限：APP_Export_Integration, HW_Battery_Power, NOISE_Pure_Emotion。"
        "evidence_quote 必须一字不差摘抄英文原文连续原句。"
    )
    test_user = (
        "review_id: PLAUD_AS_083\n"
        "text: Wanted to love this. Transcript management is clunky at best. "
        "It’s difficult extrapolating the data I need. My device no longer supports a charge either. "
        "Sending it back and will likely switch to Granola AI."
    )

    load_local_env()
    for env_key in ["LLM_MODEL_LIGHT", "LLM_MODEL_MAIN"]:
        m_name = os.environ.get(env_key)
        print(f"\n--- 正在点火实测模型：{m_name} ---")
        try:
            result, meta = call_llm_json(test_sys, test_user, model=m_name)
            print("埋点账单:", json.dumps(meta, ensure_ascii=False))
            print("拆标结果:", json.dumps(result, indent=2, ensure_ascii=False))
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code} 报错详情:", e.read().decode("utf-8", errors="ignore"))
