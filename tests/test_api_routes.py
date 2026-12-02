import asyncio
import json
import os
import unittest
from unittest.mock import patch


def _asgi_request(app, method, path, query_string="", body=b"", headers=None):
    async def _run():
        req_headers = []
        if headers:
            req_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string.encode("ascii"),
            "headers": req_headers,
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8000),
        }
        sent_body = False
        disconnect_gate = asyncio.Event()

        async def receive():
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            await disconnect_gate.wait()
            return {"type": "http.disconnect"}

        status = None
        resp_headers = {}
        chunks = []

        async def send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                resp_headers.update(
                    {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in message.get("headers", [])}
                )
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await app(scope, receive, send)
        return status, resp_headers, b"".join(chunks)

    return asyncio.run(_run())


def _asgi_websocket_initial(app, path="/ws"):
    async def _run():
        scope = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "scheme": "ws",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": [],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 8000),
            "subprotocols": [],
        }
        messages_in = [{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1000}]
        sent = []

        async def receive():
            if messages_in:
                return messages_in.pop(0)
            return {"type": "websocket.disconnect", "code": 1000}

        async def send(message):
            sent.append(message)

        await app(scope, receive, send)
        return sent

    return asyncio.run(_run())


class ApiRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["WHISPRRT_SKIP_PRELOAD"] = "1"
        from app.main import app
        from app.services.transcription import transcription_service
        from app.services.whisper import whisper_service

        cls.app = app
        cls.transcription_service = transcription_service
        cls.whisper_service = whisper_service

    def setUp(self):
        self.transcription_service.running = False
        self.transcription_service.transcript = []
        self.transcription_service.partial_text = ""

    def test_index_renders_clean_html(self):
        status, _, body = _asgi_request(self.app, "GET", "/")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertIn("/static/app.js", text)
        self.assertNotIn("bootstrap-icons.css", text)

    def test_state_changing_endpoints_require_post(self):
        for endpoint in ("/start", "/stop", "/clear"):
            status, _, _ = _asgi_request(self.app, "GET", endpoint)
            self.assertEqual(status, 405, f"GET {endpoint} should be rejected")
        status, _, body = _asgi_request(self.app, "POST", "/clear")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "cleared")

    def test_models_endpoint_reports_status(self):
        status, _, body = _asgi_request(self.app, "GET", "/models")
        self.assertEqual(status, 200)
        parsed = json.loads(body)
        self.assertIn("models", parsed)
        self.assertIn("status", parsed)
        self.assertIn("backend", parsed)

    def test_save_endpoint_streams_requested_format(self):
        self.transcription_service.transcript = [
            {
                "text": "测试句子。",
                "timestamp": "00:00:01",
                "start_seconds": 1.0,
                "end_seconds": 2.5,
                "utterance": 0,
                "segment_id": 0,
            }
        ]
        status, headers, body = _asgi_request(self.app, "GET", "/save", query_string="format=srt")
        self.assertEqual(status, 200)
        self.assertIn("00:00:01,000 --> 00:00:02,500", body.decode("utf-8"))
        self.assertIn(".srt", headers["content-disposition"])

        status, headers, body = _asgi_request(self.app, "GET", "/save", query_string="format=md")
        self.assertEqual(status, 200)
        self.assertIn("测试句子。", body.decode("utf-8"))
        self.assertIn(".md", headers["content-disposition"])

        status, _, _ = _asgi_request(self.app, "GET", "/save", query_string="format=pdf")
        self.assertEqual(status, 400)

    def test_websocket_sends_initial_model_status(self):
        events = _asgi_websocket_initial(self.app)
        self.assertEqual(events[0]["type"], "websocket.accept")
        payload = json.loads(events[1]["text"])
        self.assertEqual(payload["event"], "status")
        self.assertEqual(payload["data"]["status"], "connected")
        self.assertIn("model_status", payload["data"])

    def test_change_model_rejects_unsupported_model(self):
        status, _, body = _asgi_request(
            self.app,
            "POST",
            "/change_model",
            body=json.dumps({"model": "non-existent"}).encode("utf-8"),
            headers={"content-type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "error")

    def test_start_when_model_not_ready_returns_friendly_error(self):
        with patch.object(self.whisper_service, "status", "loading"), \
             patch.object(self.whisper_service, "model", None), \
             patch.object(self.whisper_service, "repo_id", None):
            status, _, body = _asgi_request(self.app, "POST", "/start")
        self.assertEqual(status, 200)
        parsed = json.loads(body)
        self.assertEqual(parsed["status"], "error")
        self.assertIn("加载中", parsed["message"])

    def test_sessions_crud_and_segment_edit_routes(self):
        from app.api.endpoints import sessions as sessions_endpoint
        from app.services.storage import StorageService

        mem_storage = StorageService(db_path=":memory:")
        self.addCleanup(mem_storage.close)
        sid = mem_storage.create_session(title="原始会议", source="live", model="small", language="zh")
        mem_storage.save_segments(
            sid,
            [{"segment_id": 0, "timestamp": "00:00:01", "start_seconds": 1.0, "end_seconds": 2.0, "speaker": "me", "text": "旧错字", "utterance": 0}],
            duration_seconds=2.0,
        )

        with patch.object(sessions_endpoint, "storage_service", mem_storage), \
             patch.object(self.transcription_service, "storage", mem_storage):
            status, _, body = _asgi_request(self.app, "GET", "/sessions")
            self.assertEqual(status, 200)
            self.assertEqual(len(json.loads(body)["sessions"]), 1)

            status, _, body = _asgi_request(self.app, "POST", f"/sessions/{sid}/load")
            self.assertEqual(status, 200)
            self.assertEqual(self.transcription_service.current_session_id, sid)

            status, _, body = _asgi_request(
                self.app,
                "PATCH",
                f"/sessions/{sid}",
                body=json.dumps({"title": "修订会议"}).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["title"], "修订会议")

            status, _, body = _asgi_request(
                self.app,
                "PATCH",
                f"/sessions/{sid}/segments/0",
                body=json.dumps({"text": "已修正正文"}).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(self.transcription_service.transcript[0]["text"], "已修正正文")

            status, _, body = _asgi_request(self.app, "DELETE", f"/sessions/{sid}")
            self.assertEqual(status, 200)
            self.assertEqual(mem_storage.list_sessions(), [])

    def test_pause_resume_and_file_upload_validation(self):
        status, _, body = _asgi_request(self.app, "POST", "/pause")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "error")

        status, _, body = _asgi_request(self.app, "POST", "/resume")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "error")

        with patch.object(self.whisper_service, "status", "ready"), \
             patch.object(self.whisper_service, "model", object()), \
             patch.object(self.whisper_service, "repo_id", "cached"):
            status, _, body = _asgi_request(
                self.app,
                "POST",
                "/transcribe_file",
                query_string="filename=notes.exe",
                body=b"fake",
                headers={"content-type": "application/octet-stream"},
            )
            self.assertEqual(status, 400)
            self.assertIn("不支持", json.loads(body)["message"])

    def test_audio_sources_can_toggle_live_while_running(self):
        self.transcription_service.running = True
        try:
            status, _, body = _asgi_request(
                self.app,
                "POST",
                "/audio_sources",
                body=json.dumps({"mic_enabled": False}).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
            self.assertEqual(status, 200)
            parsed = json.loads(body)
            self.assertEqual(parsed["status"], "success")
            self.assertFalse(parsed["mic_enabled"])
            self.assertFalse(self.transcription_service.mic_enabled)
        finally:
            self.transcription_service.mic_enabled = True
            self.transcription_service.running = False

    def test_favicon_returns_svg(self):
        status, headers, body = _asgi_request(self.app, "GET", "/favicon.ico")
        self.assertEqual(status, 200)
        self.assertIn("image/svg+xml", headers.get("content-type", ""))
        self.assertIn(b"<svg", body)

    def test_settings_summary_and_model_cache_routes(self):
        import tempfile
        from pathlib import Path
        from app.api.endpoints import summary as summary_endpoint
        from app.services.settings import SettingsService
        from app.services.storage import StorageService

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_settings = SettingsService(Path(tmpdir) / "settings.json")
            mem_storage = StorageService(":memory:")
            self.addCleanup(mem_storage.close)
            sid = mem_storage.create_session(title="评审会", source="live", model="small", language="zh")
            mem_storage.save_segments(
                sid,
                [{"segment_id": 0, "timestamp": "00:00:02", "start_seconds": 2.0, "end_seconds": 4.0, "speaker": "me", "text": "下周发布新版本", "utterance": 0}],
                duration_seconds=4.0,
            )

            with patch.object(summary_endpoint, "settings_service", tmp_settings), \
                 patch.object(summary_endpoint, "storage_service", mem_storage), \
                 patch.object(summary_endpoint, "generate_summary", return_value="## 会议主题\n新版本发布"):
                status, _, body = _asgi_request(
                    self.app,
                    "POST",
                    "/settings",
                    body=json.dumps({
                        "hotwords": "WhisprRT, Ollama",
                        "llm": {"base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b", "api_key": "secret"},
                    }).encode("utf-8"),
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(status, 200)
                saved = json.loads(body)["settings"]
                self.assertEqual(saved["hotwords"], "WhisprRT，Ollama")
                self.assertTrue(saved["llm"]["has_api_key"])
                self.assertNotIn("api_key", saved["llm"])

                # 非法协议应拒绝并返回 400
                status, _, _ = _asgi_request(
                    self.app,
                    "POST",
                    "/settings",
                    body=json.dumps({"llm": {"base_url": "file:///etc/passwd"}}).encode("utf-8"),
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(status, 400)

                status, _, body = _asgi_request(
                    self.app,
                    "POST",
                    "/summary/generate",
                    body=json.dumps({"session_id": sid, "preset": "meeting"}).encode("utf-8"),
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(status, 200)
                parsed = json.loads(body)
                self.assertEqual(parsed["summary"], "## 会议主题\n新版本发布")
                self.assertEqual(mem_storage.get_session(sid)["summary"], "## 会议主题\n新版本发布")

            status, _, body = _asgi_request(self.app, "GET", "/models/cache")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["status"], "success")

            status, _, _ = _asgi_request(self.app, "DELETE", "/models/cache/not-a-model")
            self.assertEqual(status, 400)

    def test_health_summary_stream_models_and_cli_transcribe(self):
        import tempfile
        from pathlib import Path
        from app import main as app_main
        from app.api.endpoints import summary as summary_endpoint
        from app.services.settings import SettingsService
        from app.services.storage import StorageService

        status, _, body = _asgi_request(self.app, "GET", "/health")
        self.assertEqual(status, 200)
        health = json.loads(body)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["version"], app_main.APP_VERSION)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_settings = SettingsService(Path(tmpdir) / "settings.json")
            mem_storage = StorageService(":memory:")
            self.addCleanup(mem_storage.close)
            sid = mem_storage.create_session(title="流式纪要测试", source="live", model="small", language="zh")
            mem_storage.save_segments(
                sid,
                [{"segment_id": 0, "timestamp": "00:00:01", "start_seconds": 1.0, "end_seconds": 3.0, "speaker": "me", "text": "周三评审上线", "utterance": 0}],
                duration_seconds=3.0,
            )

            with patch.object(summary_endpoint, "settings_service", tmp_settings), \
                 patch.object(summary_endpoint, "storage_service", mem_storage), \
                 patch.object(summary_endpoint, "list_available_models", return_value=["qwen2.5:7b", "llama3.1:8b"]), \
                 patch.object(summary_endpoint, "stream_summary", return_value=iter(["## 结论\n", "周三上线"])):
                status, _, body = _asgi_request(self.app, "GET", "/summary/models")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["models"], ["qwen2.5:7b", "llama3.1:8b"])

                status, _, body = _asgi_request(
                    self.app,
                    "POST",
                    "/summary/models",
                    body=json.dumps({
                        "base_url": "https://gateway.example.com",
                        "api_format": "anthropic-messages",
                        "api_key": "sk-ant-unsaved",
                    }).encode("utf-8"),
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)["api_format"], "anthropic-messages")

                status, headers, body = _asgi_request(
                    self.app,
                    "POST",
                    "/summary/stream",
                    body=json.dumps({
                        "session_id": sid,
                        "preset": "meeting",
                        "api_format": "anthropic-messages",
                    }).encode("utf-8"),
                    headers={"content-type": "application/json"},
                )
                self.assertEqual(status, 200)
                self.assertIn("text/event-stream", headers.get("content-type", ""))
                text = body.decode("utf-8")
                self.assertIn("event: delta", text)
                self.assertIn("event: done", text)
                self.assertIn("anthropic-messages", text)
                self.assertEqual(mem_storage.get_session(sid)["summary"], "## 结论\n周三上线")

            # CLI 离线文件转写子命令测试
            sample_audio = Path(tmpdir) / "demo.wav"
            sample_audio.write_bytes(b"RIFFfakewav")
            out_srt = Path(tmpdir) / "demo.srt"

            with patch.object(app_main.whisper_service, "load_model"), \
                 patch.object(app_main.transcription_service, "transcribe_audio_file", return_value={"status": "success", "segments": 1, "session_id": None}), \
                 patch.object(app_main.transcription_service, "export_transcript", return_value=("1\n00:00:00,000 --> 00:00:02,000\n你好\n", "text/plain", "demo.srt")):
                app_main.cli(["transcribe", str(sample_audio), "-f", "srt", "-o", str(out_srt)])
                self.assertTrue(out_srt.is_file())
                self.assertIn("你好", out_srt.read_text(encoding="utf-8"))

            with self.assertRaises(SystemExit) as exit_ctx:
                app_main.cli(["transcribe", str(Path(tmpdir) / "missing.mp3")])
            self.assertEqual(exit_ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
