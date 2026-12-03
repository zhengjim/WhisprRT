"""
用户配置持久化、本地 AI 会议纪要与数据库迁移测试
"""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error as urllib_error

from app.services.settings import SettingsService, normalize_hotwords, validate_base_url
from app.services.storage import StorageService
from app.services.summary import (
    build_transcript_text,
    generate_summary,
    list_available_models,
    stream_summary,
)


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.headers = {"Content-Type": "application/json"}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeSseResponse:
    def __init__(self, lines):
        self._lines = [line.encode("utf-8") for line in lines]
        self.headers = {"Content-Type": "text/event-stream"}

    def __iter__(self):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class SettingsServiceTests(unittest.TestCase):
    def test_persistence_masking_and_validation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "settings.json"
            svc = SettingsService(path)

            initial = svc.get_all(include_secrets=False)
            self.assertEqual(initial["hotwords"], "")
            self.assertFalse(initial["llm"]["has_api_key"])
            self.assertNotIn("api_key", initial["llm"])

            updated = svc.update(
                model="small",
                language="en",
                hotwords="WhisprRT, Kubernetes，WhisprRT\n张三",
                llm={
                    "base_url": "http://127.0.0.1:11434/v1/",
                    "api_format": "anthropic-messages",
                    "model": "qwen2.5:14b",
                    "api_key": "sk-secret-token",
                    "preset": "brief",
                },
            )
            self.assertEqual(updated["model"], "small")
            self.assertEqual(updated["language"], "en")
            self.assertEqual(updated["hotwords"], "WhisprRT，Kubernetes，张三")
            self.assertEqual(updated["llm"]["base_url"], "http://127.0.0.1:11434/v1")
            self.assertEqual(updated["llm"]["api_format"], "anthropic-messages")
            self.assertTrue(updated["llm"]["has_api_key"])
            self.assertNotIn("api_key", updated["llm"])

            # 重新加载应保留所有持久化字段与密钥
            reloaded = SettingsService(path)
            full = reloaded.get_all(include_secrets=True)
            self.assertEqual(full["model"], "small")
            self.assertEqual(full["llm"]["api_format"], "anthropic-messages")
            self.assertEqual(full["llm"]["api_key"], "sk-secret-token")

            # POSIX 下文件权限应为仅所有者可读写的 0600
            if os.name == "posix":
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

            # 清除密钥后 has_api_key 归 False
            cleared = reloaded.update(llm={"clear_api_key": True})
            self.assertFalse(cleared["llm"]["has_api_key"])
            self.assertEqual(reloaded.get_all(include_secrets=True)["llm"]["api_key"], "")

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            validate_base_url("file:///etc/passwd")
        with self.assertRaises(ValueError):
            validate_base_url("ftp://127.0.0.1/v1")
        self.assertEqual(validate_base_url(""), "")

        self.assertEqual(normalize_hotwords("A、B；C\nA"), "A，B；C")
        self.assertEqual(normalize_hotwords("A、B;C\nA"), "A，B，C")

        with tempfile.TemporaryDirectory() as tmpdir:
            svc = SettingsService(Path(tmpdir) / "settings.json")
            with self.assertRaises(ValueError):
                svc.update(llm={"base_url": ""})
            with self.assertRaises(ValueError):
                svc.update(model="nonexistent")
            with self.assertRaises(ValueError):
                svc.update(language="fr")
            with self.assertRaises(ValueError):
                svc.update(llm={"preset": "unknown"})
            with self.assertRaises(ValueError):
                svc.update(llm={"api_format": "gemini-unknown"})


class SummaryServiceTests(unittest.TestCase):
    def test_build_transcript_text_includes_timestamp_and_speaker(self):
        text = build_transcript_text([
            {"timestamp": "00:00:05", "speaker": "me", "text": "今天同步下发布计划"},
            {"timestamp": "00:00:12", "speaker": "system", "text": "好的，先看测试进度"},
        ])
        self.assertIn("[00:00:05] [我] 今天同步下发布计划", text)
        self.assertIn("[00:00:12] [对方] 好的，先看测试进度", text)

    def test_generate_summary_calls_openai_compatible_endpoint(self):
        captured = {}

        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["auth"] = req.headers.get("Authorization")
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return _FakeHttpResponse({
                "choices": [{"message": {"content": "## 会议主题\n发布 v0.4 版本"}}]
            })

        with patch("app.services.summary.urllib.request.urlopen", side_effect=fake_urlopen):
            result = generate_summary(
                [{"timestamp": "00:00:01", "speaker": "me", "text": "本周五发布 v0.4"}],
                base_url="http://127.0.0.1:11434/v1/",
                model="qwen2.5:7b",
                api_key="local-key",
                preset="meeting",
            )

        self.assertEqual(result, "## 会议主题\n发布 v0.4 版本")
        self.assertEqual(captured["url"], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer local-key")
        self.assertEqual(captured["payload"]["model"], "qwen2.5:7b")

    def test_generate_summary_reports_friendly_errors(self):
        with self.assertRaises(ValueError):
            generate_summary([], base_url="http://127.0.0.1:11434/v1", model="qwen2.5:7b")

        with patch(
            "app.services.summary.urllib.request.urlopen",
            side_effect=urllib_error.URLError("Connection refused"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                generate_summary(
                    [{"text": "测试对话"}],
                    base_url="http://127.0.0.1:11434/v1",
                    model="qwen2.5:7b",
                )
            self.assertIn("无法连接到 AI 服务", str(ctx.exception))

        http_err = urllib_error.HTTPError(
            "http://127.0.0.1:11434/v1/chat/completions",
            404,
            "Not Found",
            hdrs={},
            fp=io.BytesIO(b'{"error": "model not found"}'),
        )
        with patch("app.services.summary.urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(RuntimeError) as ctx:
                generate_summary(
                    [{"text": "测试对话"}],
                    base_url="http://127.0.0.1:11434/v1",
                    model="missing-model",
                )
            self.assertIn("404", str(ctx.exception))

    def test_list_available_models_supports_openai_and_ollama_fallback(self):
        with patch(
            "app.services.summary.urllib.request.urlopen",
            return_value=_FakeHttpResponse({"data": [{"id": "qwen2.5:7b"}, {"id": "llama3.1:8b"}]}),
        ):
            models = list_available_models("http://127.0.0.1:11434/v1")
        self.assertEqual(models, ["qwen2.5:7b", "llama3.1:8b"])

        calls = []

        def ollama_fallback(req, timeout=0):
            calls.append(req.full_url)
            if req.full_url.endswith("/v1/models"):
                raise urllib_error.URLError("not supported")
            return _FakeHttpResponse({"models": [{"name": "deepseek-r1:7b"}]})

        with patch("app.services.summary.urllib.request.urlopen", side_effect=ollama_fallback):
            models = list_available_models("http://127.0.0.1:11434/v1")
        self.assertEqual(models, ["deepseek-r1:7b"])
        self.assertTrue(any(url.endswith("/api/tags") for url in calls))

    def test_stream_summary_parses_sse_deltas_and_json_fallback(self):
        sse_lines = [
            'data: {"choices":[{"delta":{"content":"## 要点\\n"}}]}\n',
            'data: {"choices":[{"delta":{"content":"- 完成发布"}}]}\n',
            'data: [DONE]\n',
        ]
        with patch("app.services.summary.urllib.request.urlopen", return_value=_FakeSseResponse(sse_lines)):
            chunks = list(stream_summary(
                [{"text": "今天完成发布"}],
                base_url="http://127.0.0.1:11434/v1",
                model="qwen2.5:7b",
            ))
        self.assertEqual(chunks, ["## 要点\n", "- 完成发布"])

        with patch(
            "app.services.summary.urllib.request.urlopen",
            return_value=_FakeHttpResponse({"choices": [{"message": {"content": "降级完整内容"}}]}),
        ):
            fallback_chunks = list(stream_summary(
                [{"text": "今天完成发布"}],
                base_url="http://127.0.0.1:11434/v1",
                model="qwen2.5:7b",
            ))
        self.assertEqual(fallback_chunks, ["降级完整内容"])

    def test_anthropic_messages_sync_stream_and_models_support(self):
        captured = []

        def fake_sync(req, timeout=0):
            captured.append({
                "url": req.full_url,
                "headers": {k.lower(): v for k, v in req.header_items()},
                "payload": json.loads(req.data.decode("utf-8")),
            })
            return _FakeHttpResponse({
                "id": "msg_123",
                "type": "message",
                "content": [
                    {"type": "thinking", "thinking": "内部思考不应输出"},
                    {"type": "text", "text": "## 会议纪要\n"},
                    {"type": "text", "text": "- 支持 Anthropic 网关"},
                ],
            })

        with patch("app.services.summary.urllib.request.urlopen", side_effect=fake_sync):
            # 1) 不带 /v1 的网关地址自动补 /v1/messages
            summary = generate_summary(
                [{"timestamp": "00:00:02", "speaker": "me", "text": "接入 Anthropic 网关"}],
                base_url="https://gateway.example.com/anthropic/",
                model="claude-sonnet-4-5",
                api_key="sk-ant-test",
                api_format="anthropic-messages",
            )
            # 2) 已带 /v1 的网关地址不重复拼 /v1
            generate_summary(
                [{"text": "测试带 v1"}],
                base_url="https://api.anthropic.com/v1",
                model="claude-sonnet-4-5",
                api_key="sk-ant-test",
                api_format="anthropic-messages",
            )
            # 3) 已带 /messages 的完整端点直接使用
            generate_summary(
                [{"text": "测试完整端点"}],
                base_url="https://proxy.example.com/v1/messages",
                model="claude-sonnet-4-5",
                api_key="sk-ant-test",
                api_format="anthropic-messages",
            )

        self.assertEqual(summary, "## 会议纪要\n- 支持 Anthropic 网关")
        self.assertEqual(captured[0]["url"], "https://gateway.example.com/anthropic/v1/messages")
        self.assertEqual(captured[1]["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual(captured[2]["url"], "https://proxy.example.com/v1/messages")
        self.assertEqual(captured[0]["headers"].get("x-api-key"), "sk-ant-test")
        self.assertEqual(captured[0]["headers"].get("anthropic-version"), "2023-06-01")
        self.assertNotIn("authorization", captured[0]["headers"])
        self.assertIn("system", captured[0]["payload"])
        self.assertEqual(captured[0]["payload"]["max_tokens"], 4096)
        self.assertEqual(captured[0]["payload"]["messages"][0]["role"], "user")

        # 流式 SSE（跳过 thinking_delta，保留 text_delta，遇 message_stop 结束）
        sse_lines = [
            'event: message_start\n',
            'data: {"type":"message_start","message":{"id":"msg_1"}}\n',
            'event: content_block_delta\n',
            'data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"忽略"}}\n',
            'event: content_block_delta\n',
            'data: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"## 核心结论\\n"}}\n',
            'event: content_block_delta\n',
            'data: {"type":"content_block_delta","index":1,"delta":{"type":"text_delta","text":"- 网关已打通"}}\n',
            'event: message_stop\n',
            'data: {"type":"message_stop"}\n',
        ]
        with patch("app.services.summary.urllib.request.urlopen", return_value=_FakeSseResponse(sse_lines)):
            chunks = list(stream_summary(
                [{"text": "网关已打通"}],
                base_url="https://api.anthropic.com/v1",
                model="claude-sonnet-4-5",
                api_key="sk-ant-test",
                api_format="anthropic-messages",
            ))
        self.assertEqual(chunks, ["## 核心结论\n", "- 网关已打通"])

        # 流式返回 error 事件时应明确报错
        error_sse = [
            'event: error\n',
            'data: {"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}\n',
        ]
        with patch("app.services.summary.urllib.request.urlopen", return_value=_FakeSseResponse(error_sse)):
            with self.assertRaises(RuntimeError) as ctx:
                list(stream_summary(
                    [{"text": "测试报错"}],
                    base_url="https://api.anthropic.com/v1",
                    model="claude-sonnet-4-5",
                    api_format="anthropic-messages",
                ))
        self.assertIn("invalid x-api-key", str(ctx.exception))

        # 模型探测：Anthropic /v1/models 携带 x-api-key 与 anthropic-version
        model_req = {}

        def fake_models(req, timeout=0):
            model_req["url"] = req.full_url
            model_req["headers"] = {k.lower(): v for k, v in req.header_items()}
            return _FakeHttpResponse({"data": [{"id": "claude-sonnet-4-5"}, {"id": "claude-3-7-sonnet"}]})

        with patch("app.services.summary.urllib.request.urlopen", side_effect=fake_models):
            models = list_available_models(
                "https://gateway.example.com",
                api_key="sk-ant-key",
                api_format="anthropic-messages",
            )
        self.assertEqual(models, ["claude-sonnet-4-5", "claude-3-7-sonnet"])
        self.assertEqual(model_req["url"], "https://gateway.example.com/v1/models")
        self.assertEqual(model_req["headers"].get("x-api-key"), "sk-ant-key")
        self.assertEqual(model_req["headers"].get("anthropic-version"), "2023-06-01")


class StorageSummaryMigrationTests(unittest.TestCase):
    def test_legacy_db_migrates_summary_column_and_persists(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "legacy.db"
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'live',
                    model TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'zh',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    preview TEXT NOT NULL DEFAULT '',
                    char_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    segment_id INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    start_seconds REAL NOT NULL DEFAULT 0,
                    end_seconds REAL NOT NULL DEFAULT 0,
                    speaker TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL,
                    utterance INTEGER NOT NULL DEFAULT 0
                );
                INSERT INTO sessions (title, created_at, updated_at)
                VALUES ('历史旧库记录', '2026-01-01T10:00:00', '2026-01-01T10:00:00');
                """
            )
            conn.commit()
            conn.close()

            storage = StorageService(db_path)
            try:
                self.assertTrue(storage.update_session_summary(1, "## 会议要点\n完成迁移"))
                session = storage.get_session(1)
                self.assertEqual(session["summary"], "## 会议要点\n完成迁移")
                self.assertEqual(session["summaries"]["meeting"], "## 会议要点\n完成迁移")

                # 分别生成要点速览与口语润色，互不覆盖已保存的会议纪要
                self.assertTrue(storage.update_session_summary(1, "- 要点一\n- 要点二", preset="brief"))
                self.assertTrue(storage.update_session_summary(1, "润色后的书面表达。", preset="polish"))
                updated = storage.get_session(1)
                self.assertEqual(updated["summaries"]["meeting"], "## 会议要点\n完成迁移")
                self.assertEqual(updated["summaries"]["brief"], "- 要点一\n- 要点二")
                self.assertEqual(updated["summaries"]["polish"], "润色后的书面表达。")

                listed = storage.list_sessions(query="要点一")
                self.assertEqual(len(listed), 1)
                self.assertTrue(listed[0]["has_summary"])
                self.assertCountEqual(listed[0]["summary_presets"], ["meeting", "brief", "polish"])
            finally:
                storage.close()


if __name__ == "__main__":
    unittest.main()
