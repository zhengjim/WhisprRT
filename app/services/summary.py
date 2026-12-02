"""
本地 / OpenAI 兼容接口 AI 会议纪要生成服务（基于标准库 urllib，零额外依赖）
"""
import json
import urllib.error
import urllib.request

from app.services.settings import SUMMARY_PRESETS, validate_base_url

PRESET_PROMPTS = {
    "meeting": (
        "你是一位专业严谨的中文会议纪要整理助手。请根据用户提供的语音转写记录，"
        "整理成结构清晰的 Markdown 会议纪要，包含：\n"
        "1. **核心摘要**（2-3 句话概括本次主题与结论）\n"
        "2. **关键讨论要点**（按主题分条列出，保留重要数据与决定）\n"
        "3. **待办与行动项**（若有明确负责人或截止时间请标明；若无则注明暂无）\n"
        "要求：严格忠实于原文，不要编造未提及的信息，修正明显的口语同音错别字。"
    ),
    "brief": (
        "你是一位高效的信息提炼助手。请将用户提供的语音转写记录精炼为 3-6 条简洁的 "
        "Markdown 要点，直击重点，去除冗余口语与重复表达，不编造原文未提及的信息。"
    ),
    "polish": (
        "你是一位文字编辑助手。请将用户提供的口语转写内容整理润色为通顺、逻辑清晰、"
        "分段合理的书面文章（Markdown 格式），去除语气词、口吃与重复，保留全部核心信息与原意。"
    ),
}

PRESET_LABELS = {
    "meeting": "会议纪要",
    "brief": "要点速览",
    "polish": "口语润色",
}


def build_transcript_text(segments):
    """将分段记录拼接为带时间戳和说话人的可读文本。"""
    speaker_map = {"me": "我", "system": "对方"}
    lines = []
    for item in segments:
        if isinstance(item, dict):
            stamp = item.get("timestamp", "")
            speaker = speaker_map.get(item.get("speaker") or "", "")
            prefix = f"[{stamp}] " if stamp else ""
            if speaker:
                prefix += f"[{speaker}] "
            text = str(item.get("text", "")).strip()
            if text:
                lines.append(f"{prefix}{text}")
        else:
            text = str(item).strip()
            if text:
                lines.append(text)
    return "\n".join(lines)


def _chat_completions_endpoint(base_url):
    clean = validate_base_url(base_url)
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def generate_summary(
    segments,
    *,
    base_url,
    model,
    api_key="",
    preset="meeting",
    timeout=90,
):
    """
    调用本地 Ollama / LM Studio 或 OpenAI 兼容接口生成会议纪要。
    """
    if preset not in SUMMARY_PRESETS:
        raise ValueError(f"不支持的纪要模板: {preset}")
    transcript_text = build_transcript_text(segments)
    if not transcript_text:
        raise ValueError("当前没有可供整理的转写文字")
    if not (model or "").strip():
        raise ValueError("请先填写要使用的 AI 模型名称（例如 qwen2.5:7b）")

    endpoint = _chat_completions_endpoint(base_url)
    # 防止超长会议一次撑爆小模型上下文，保留前 24000 字符并明确提示
    max_chars = 24000
    if len(transcript_text) > max_chars:
        transcript_text = transcript_text[:max_chars] + "\n\n[注：原文较长，已截断后续部分]"

    payload = {
        "model": model.strip(),
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": PRESET_PROMPTS[preset]},
            {"role": "user", "content": f"以下是语音转写全文：\n\n{transcript_text}"},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise RuntimeError(f"AI 接口返回错误（HTTP {exc.code}）: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"无法连接到 AI 服务（{endpoint}）。如使用本地 Ollama，请先确认已启动服务并拉取模型 {model}。详情: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise RuntimeError("AI 生成纪要超时，请检查本地模型推理速度或稍后重试。") from exc

    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"AI 接口返回格式异常，无法解析纪要内容: {exc}") from exc

    summary = (content or "").strip()
    if not summary:
        raise RuntimeError("AI 接口返回了空内容，请检查模型状态后重试。")
    return summary
