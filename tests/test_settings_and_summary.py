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
from app.services.summary import build_transcript_text, generate_summary


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._body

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
                    "model": "qwen2.5:14b",
                    "api_key": "sk-secret-token",
                    "preset": "brief",
                },
            )
            self.assertEqual(updated["model"], "small")
            self.assertEqual(updated["language"], "en")
            self.assertEqual(updated["hotwords"], "WhisprRT，Kubernetes，张三")
            self.assertEqual(updated["llm"]["base_url"], "http://127.0.0.1:11434/v1")
            self.assertTrue(updated["llm"]["has_api_key"])
            self.assertNotIn("api_key", updated["llm"])

            # 重新加载应保留所有持久化字段与密钥
            reloaded = SettingsService(path)
            full = reloaded.get_all(include_secrets=True)
            self.assertEqual(full["model"], "small")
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
            self.addCleanup(storage.close)
            self.assertTrue(storage.update_session_summary(1, "## 会议要点\n完成迁移"))
            session = storage.get_session(1)
            self.assertEqual(session["summary"], "## 会议要点\n完成迁移")


if __name__ == "__main__":
    unittest.main()
