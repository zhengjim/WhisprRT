"""
AI 会议纪要生成服务（基于标准库 urllib，零额外依赖）
支持本地 Ollama / LM Studio 及任意 OpenAI（chat/completions）与 Anthropic（messages）兼容 AI 网关，
提供同步生成、SSE 流式输出与网关可用模型探测。
"""
import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

from app.services.settings import LLM_API_FORMATS, SUMMARY_PRESETS, validate_base_url

ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_DEFAULT_MAX_TOKENS = 4096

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

API_FORMAT_LABELS = {
    "openai-chat": "OpenAI 兼容 (chat/completions)",
    "anthropic-messages": "Anthropic 兼容 (messages)",
}


def _normalize_api_format(api_format):
    fmt = (api_format or "openai-chat").strip()
    if fmt not in LLM_API_FORMATS:
        raise ValueError(f"不支持的接口协议格式: {fmt}")
    return fmt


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


def _chat_endpoint(base_url, api_format="openai-chat"):
    fmt = _normalize_api_format(api_format)
    clean = validate_base_url(base_url)
    if not clean:
        raise ValueError("接口地址不能为空")

    if fmt == "anthropic-messages":
        if clean.endswith("/messages"):
            return clean
        if clean.endswith("/v1"):
            return f"{clean}/messages"
        return f"{clean}/v1/messages"

    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def _models_endpoints(base_url, api_format="openai-chat"):
    """根据协议格式构造模型列表探测端点（OpenAI /models、Anthropic /v1/models 及 Ollama /api/tags 回退）。"""
    fmt = _normalize_api_format(api_format)
    clean = validate_base_url(base_url)
    if not clean:
        raise ValueError("接口地址不能为空")

    for suffix in ("/chat/completions", "/messages"):
        if clean.endswith(suffix):
            clean = clean[: -len(suffix)]
            break

    endpoints = []
    if fmt == "anthropic-messages":
        if clean.endswith("/v1"):
            endpoints.append(f"{clean}/models")
        else:
            endpoints.append(f"{clean}/v1/models")
            endpoints.append(f"{clean}/models")
        return endpoints

    endpoints.append(f"{clean}/models")
    parsed = urlparse(clean)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    ollama_tags = f"{origin}/api/tags"
    if ollama_tags not in endpoints:
        endpoints.append(ollama_tags)
    return endpoints


def _auth_headers(api_format, api_key=""):
    headers = {}
    clean_key = (api_key or "").strip()
    if api_format == "anthropic-messages":
        headers["anthropic-version"] = ANTHROPIC_VERSION
        if clean_key:
            headers["x-api-key"] = clean_key
    elif clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"
    return headers


def list_available_models(base_url, *, api_key="", api_format="openai-chat", timeout=8):
    """
    探测本地或远程 AI 网关（OpenAI / Anthropic 兼容及 Ollama）当前可用的模型列表。
    """
    fmt = _normalize_api_format(api_format)
    endpoints = _models_endpoints(base_url, fmt)
    headers = {"Accept": "application/json", **_auth_headers(fmt, api_key)}

    last_error = None
    for endpoint in endpoints:
        req = urllib.request.Request(endpoint, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
        except Exception as exc:
            last_error = exc
            continue

        names = []
        if isinstance(data, dict):
            if isinstance(data.get("data"), list):
                for item in data["data"]:
                    if isinstance(item, dict) and item.get("id"):
                        names.append(str(item["id"]).strip())
            elif isinstance(data.get("models"), list):
                for item in data["models"]:
                    if isinstance(item, dict) and (item.get("name") or item.get("model") or item.get("id")):
                        names.append(str(item.get("name") or item.get("model") or item.get("id")).strip())
        seen = []
        for name in names:
            if name and name not in seen:
                seen.append(name)
        return seen

    raise RuntimeError(
        f"无法获取 AI 网关模型列表（{endpoints[0]}），请检查接口地址、协议格式、API Key 或服务状态。详情: {last_error}"
    ) from last_error


def _build_chat_request(
    segments,
    *,
    base_url,
    model,
    api_key="",
    preset="meeting",
    api_format="openai-chat",
    stream=False,
):
    fmt = _normalize_api_format(api_format)
    if preset not in SUMMARY_PRESETS:
        raise ValueError(f"不支持的纪要模板: {preset}")
    transcript_text = build_transcript_text(segments)
    if not transcript_text:
        raise ValueError("当前没有可供整理的转写文字")
    if not (model or "").strip():
        raise ValueError("请先填写要使用的 AI 模型名称（例如 qwen2.5:7b 或 claude-sonnet-4-5）")

    endpoint = _chat_endpoint(base_url, fmt)
    # 防止超长会议一次撑爆小模型上下文，保留前 24000 字符并明确提示
    max_chars = 24000
    if len(transcript_text) > max_chars:
        transcript_text = transcript_text[:max_chars] + "\n\n[注：原文较长，已截断后续部分]"

    user_prompt = f"以下是语音转写全文：\n\n{transcript_text}"
    if fmt == "anthropic-messages":
        payload = {
            "model": model.strip(),
            "max_tokens": ANTHROPIC_DEFAULT_MAX_TOKENS,
            "temperature": 0.2,
            "stream": bool(stream),
            "system": PRESET_PROMPTS[preset],
            "messages": [
                {"role": "user", "content": user_prompt},
            ],
        }
    else:
        payload = {
            "model": model.strip(),
            "temperature": 0.2,
            "stream": bool(stream),
            "messages": [
                {"role": "system", "content": PRESET_PROMPTS[preset]},
                {"role": "user", "content": user_prompt},
            ],
        }

    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        **_auth_headers(fmt, api_key),
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    return req, endpoint, fmt


def _extract_error_message(data):
    if not isinstance(data, dict):
        return ""
    err = data.get("error")
    if isinstance(err, dict):
        return str(err.get("message") or err.get("type") or err).strip()
    if isinstance(err, str):
        return err.strip()
    return ""


def _extract_text_from_response(data, api_format):
    err_msg = _extract_error_message(data)
    if err_msg:
        raise RuntimeError(f"AI 网关返回错误: {err_msg}")

    if api_format == "anthropic-messages":
        content_blocks = data.get("content")
        if not isinstance(content_blocks, list):
            raise KeyError("缺少 content 字段")
        parts = []
        for block in content_blocks:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type in (None, "text") and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "".join(parts).strip()

    raw_content = data["choices"][0]["message"]["content"]
    if isinstance(raw_content, list):
        parts = [
            str(block.get("text", ""))
            for block in raw_content
            if isinstance(block, dict) and block.get("type") in (None, "text")
        ]
        return "".join(parts).strip()
    return str(raw_content or "").strip()


def _extract_stream_delta(chunk, api_format):
    """
    解析单条流式事件 JSON，返回 (piece_text, should_stop)。
    若事件本身是网关错误对象，则直接抛出 RuntimeError。
    """
    if not isinstance(chunk, dict):
        return "", False

    err_msg = _extract_error_message(chunk)
    if err_msg or chunk.get("type") == "error":
        raise RuntimeError(f"AI 网关流式响应错误: {err_msg or chunk}")

    if api_format == "anthropic-messages":
        event_type = chunk.get("type")
        if event_type == "message_stop":
            return "", True
        if event_type == "content_block_delta":
            delta = chunk.get("delta") or {}
            if delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                return delta["text"], False
            return "", False
        if event_type == "content_block_start":
            block = chunk.get("content_block") or {}
            if block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"]:
                return block["text"], False
        return "", False

    choices = chunk.get("choices") or []
    if not choices:
        return "", False
    delta = choices[0].get("delta") or {}
    piece = delta.get("content")
    if piece is None:
        message = choices[0].get("message") or {}
        piece = message.get("content")
    return (str(piece) if piece else ""), False


def _wrap_http_error(exc, endpoint, model):
    if isinstance(exc, urllib.error.HTTPError):
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        return RuntimeError(f"AI 接口返回错误（HTTP {exc.code}）: {detail or exc.reason}")
    if isinstance(exc, urllib.error.URLError):
        return RuntimeError(
            f"无法连接到 AI 服务（{endpoint}）。请检查网关地址、网络连通性或确认模型 {model} 可用。详情: {exc.reason}"
        )
    if isinstance(exc, TimeoutError):
        return RuntimeError("AI 生成纪要超时，请检查网关响应速度或稍后重试。")
    return RuntimeError(f"调用 AI 服务失败: {exc}")


def generate_summary(
    segments,
    *,
    base_url,
    model,
    api_key="",
    preset="meeting",
    api_format="openai-chat",
    timeout=90,
):
    """
    调用本地或远程 AI 网关（OpenAI / Anthropic 兼容协议）生成会议纪要（同步整篇返回）。
    """
    req, endpoint, fmt = _build_chat_request(
        segments,
        base_url=base_url,
        model=model,
        api_key=api_key,
        preset=preset,
        api_format=api_format,
        stream=False,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise _wrap_http_error(exc, endpoint, model) from exc

    try:
        data = json.loads(raw)
        summary = _extract_text_from_response(data, fmt)
    except RuntimeError:
        raise
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"AI 接口返回格式异常，无法解析纪要内容: {exc}") from exc

    if not summary:
        raise RuntimeError("AI 接口返回了空内容，请检查模型状态与协议格式后重试。")
    return summary


def stream_summary(
    segments,
    *,
    base_url,
    model,
    api_key="",
    preset="meeting",
    api_format="openai-chat",
    timeout=120,
):
    """
    以流式（SSE）方式调用 OpenAI 或 Anthropic 兼容 AI 网关，逐块 yield 文本增量。
    若服务端忽略 stream 参数而直接返回完整 JSON，也会自动兼容解析并输出。
    """
    req, endpoint, fmt = _build_chat_request(
        segments,
        base_url=base_url,
        model=model,
        api_key=api_key,
        preset=preset,
        api_format=api_format,
        stream=True,
    )
    yielded_any = False
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = ""
            if hasattr(resp, "headers") and resp.headers:
                content_type = str(resp.headers.get("Content-Type", "")).lower()

            if "application/json" in content_type and "text/event-stream" not in content_type:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                content = _extract_text_from_response(data, fmt)
                if content:
                    yielded_any = True
                    yield content
                else:
                    raise RuntimeError("AI 接口返回了空内容，请检查模型状态与协议格式后重试。")
                return

            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line or line.startswith(":") or line.startswith("event:"):
                    continue
                if line.startswith("data:"):
                    payload_str = line[5:].strip()
                elif line.startswith("{"):
                    # 兼容部分直接输出 NDJSON 的推理服务
                    payload_str = line
                else:
                    continue

                if payload_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_str)
                except json.JSONDecodeError:
                    continue

                piece, should_stop = _extract_stream_delta(chunk, fmt)
                if piece:
                    yielded_any = True
                    yield piece
                if should_stop:
                    break
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise _wrap_http_error(exc, endpoint, model) from exc

    if not yielded_any:
        raise RuntimeError("AI 接口未返回有效纪要内容，请检查模型状态与协议格式后重试。")
