"""
本地用户配置持久化服务（记忆语言、模型、热词词典与本地 AI 纪要接口设置）
"""
import json
import os
import re
import threading
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlparse

from app.config import AVAILABLE_MODELS, DEFAULT_LANGUAGE, DEFAULT_MODEL
from app.core.logging import logger

DEFAULT_SETTINGS = {
    "model": DEFAULT_MODEL,
    "language": DEFAULT_LANGUAGE,
    "hotwords": "",
    "llm": {
        "base_url": "http://127.0.0.1:11434/v1",
        "api_format": "openai-chat",
        "model": "qwen2.5:7b",
        "api_key": "",
        "preset": "meeting",
    },
}

SUMMARY_PRESETS = ("meeting", "brief", "polish")
LLM_API_FORMATS = ("openai-chat", "anthropic-messages")


def _default_settings_path():
    env_path = os.getenv("WHISPRRT_SETTINGS_PATH")
    if env_path:
        return Path(env_path)
    base_dir = Path.home() / ".whisprrt"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "settings.json"


def normalize_hotwords(raw_text):
    """将用户输入的热词规整为简洁的逗号分隔词表（去重、限长防破坏解码）。"""
    if not raw_text:
        return ""
    tokens = re.split(r"[,，、;\n\r]+", str(raw_text))
    cleaned = []
    seen = set()
    for token in tokens:
        word = token.strip()
        if not word:
            continue
        key = word.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(word[:40])
        if len(cleaned) >= 40:
            break
    return "，".join(cleaned)


def validate_base_url(url):
    """校验 LLM 接口地址必须为合法的 http/https URL。"""
    text = (url or "").strip().rstrip("/")
    if not text:
        return ""
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("接口地址必须以 http:// 或 https:// 开头")
    return text


class SettingsService:
    """线程安全的本地 JSON 配置持久化服务。"""

    def __init__(self, settings_path=None):
        self.path = Path(settings_path) if settings_path else _default_settings_path()
        self._lock = threading.Lock()
        self._data = deepcopy(DEFAULT_SETTINGS)
        self._load()

    def _load(self):
        if not self.path.is_file():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                return
            if loaded.get("model") in AVAILABLE_MODELS:
                self._data["model"] = loaded["model"]
            if loaded.get("language") in ("zh", "en", "auto"):
                self._data["language"] = loaded["language"]
            if isinstance(loaded.get("hotwords"), str):
                self._data["hotwords"] = normalize_hotwords(loaded["hotwords"])
            if isinstance(loaded.get("llm"), dict):
                llm = loaded["llm"]
                if isinstance(llm.get("base_url"), str):
                    try:
                        valid = validate_base_url(llm["base_url"])
                        if valid:
                            self._data["llm"]["base_url"] = valid
                    except ValueError:
                        pass
                if isinstance(llm.get("model"), str) and llm["model"].strip():
                    self._data["llm"]["model"] = llm["model"].strip()[:120]
                if llm.get("api_format") in LLM_API_FORMATS:
                    self._data["llm"]["api_format"] = llm["api_format"]
                if isinstance(llm.get("api_key"), str):
                    self._data["llm"]["api_key"] = llm["api_key"].strip()
                if llm.get("preset") in SUMMARY_PRESETS:
                    self._data["llm"]["preset"] = llm["preset"]
        except Exception as exc:
            logger.warning("读取本地配置文件失败，使用默认值: %s", exc)

    def _save_locked(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.path.with_suffix(".tmp")
            tmp_path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            tmp_path.replace(self.path)
        except Exception as exc:
            logger.warning("保存本地配置文件失败: %s", exc)

    def get_all(self, include_secrets=False):
        with self._lock:
            snapshot = deepcopy(self._data)
        if not include_secrets:
            has_key = bool(snapshot["llm"].pop("api_key", ""))
            snapshot["llm"]["has_api_key"] = has_key
        return snapshot

    def get_hotwords(self):
        with self._lock:
            return self._data.get("hotwords", "")

    def update(self, *, model=None, language=None, hotwords=None, llm=None):
        with self._lock:
            if model is not None:
                if model not in AVAILABLE_MODELS:
                    raise ValueError(f"不支持的模型: {model}")
                self._data["model"] = model
            if language is not None:
                if language not in ("zh", "en", "auto"):
                    raise ValueError(f"不支持的语言: {language}")
                self._data["language"] = language
            if hotwords is not None:
                self._data["hotwords"] = normalize_hotwords(hotwords)
            if isinstance(llm, dict):
                if "base_url" in llm and llm["base_url"] is not None:
                    valid_url = validate_base_url(llm["base_url"])
                    if not valid_url:
                        raise ValueError("接口地址不能为空")
                    self._data["llm"]["base_url"] = valid_url
                if "api_format" in llm and llm["api_format"] is not None:
                    if llm["api_format"] not in LLM_API_FORMATS:
                        raise ValueError(f"不支持的接口协议格式: {llm['api_format']}")
                    self._data["llm"]["api_format"] = llm["api_format"]
                if "model" in llm and llm["model"] is not None:
                    clean_model = str(llm["model"]).strip()
                    if not clean_model:
                        raise ValueError("模型名称不能为空")
                    self._data["llm"]["model"] = clean_model[:120]
                if "preset" in llm and llm["preset"] is not None:
                    if llm["preset"] not in SUMMARY_PRESETS:
                        raise ValueError(f"不支持的纪要模板: {llm['preset']}")
                    self._data["llm"]["preset"] = llm["preset"]
                if llm.get("clear_api_key"):
                    self._data["llm"]["api_key"] = ""
                elif "api_key" in llm and llm["api_key"] is not None:
                    key_val = str(llm["api_key"]).strip()
                    if key_val:
                        self._data["llm"]["api_key"] = key_val
            self._save_locked()
        return self.get_all(include_secrets=False)


settings_service = SettingsService()
