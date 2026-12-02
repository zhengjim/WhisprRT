import importlib.util
import logging
import sys
import threading
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def load_service():
    packages = {name: types.ModuleType(name) for name in
                ("app", "app.services", "app.core", "app.core.logging", "app.config",
                 "app.services.whisper", "app.services.audio", "app.services.vad")}
    for name in ("app", "app.services", "app.core"):
        packages[name].__path__ = []
    packages["app.core.logging"].logger = logging.getLogger("test")
    config = packages["app.config"]
    config.SAMPLE_RATE, config.BLOCK_SIZE, config.BUFFER_SECONDS = 16000, 2000, 3
    config.DEFAULT_LANGUAGE = "zh"
    config.ANTI_HALLUCINATION_CONFIG = dict(energy_threshold=0.015, confidence_threshold=0.5,
                                            silence_threshold=0.01, zcr_threshold=0.15)
    config.HALLUCINATION_PATTERNS = []
    audio = types.SimpleNamespace(current_device=None, system_device=None)
    model = types.SimpleNamespace(device="metal", backend="mlx")
    packages["app.services.audio"].audio_service = audio
    packages["app.services.whisper"].whisper_service = model
    packages["app.services.vad"].VoiceActivityDetector = lambda *_: (lambda samples: bool(np.max(np.abs(samples)) > .01))
    with patch.dict(sys.modules, packages):
        for name, path in (("app.services.streaming", "app/services/streaming.py"),
                           ("transcription_under_test", "app/services/transcription.py")):
            spec = importlib.util.spec_from_file_location(name, ROOT / path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
    return module.TranscriptionService(), audio, model


class LifecycleTests(unittest.TestCase):
    def test_stop_drains_short_tail_and_emits_stopped_after_final(self):
        service, audio, model = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        started = threading.Event()
        @contextmanager
        def stream(**kwargs):
            kwargs["callback"](np.full((3200, 1), 0.1, dtype=np.float32), 3200,
                               types.SimpleNamespace(inputBufferAdcTime=10.0), None)
            started.set()
            yield
        audio.create_input_stream = stream
        word = {"word": "好的", "start": 0.0, "end": 0.2}
        model.transcribe = lambda samples, language: ([types.SimpleNamespace(
            words=[word], text="好的", start=0.0, end=0.2)], None)
        self.assertEqual(service.start()["status"], "started")
        self.assertTrue(started.wait(2))
        self.assertEqual(service.stop()["status"], "stopping")
        service.worker.join(2)
        self.assertFalse(service.worker.is_alive())
        self.assertEqual([i["text"] for i in service.transcript], ["好的"])
        final_index = next(i for i, e in enumerate(events) if e[0] == "transcription")
        stop_index = next(i for i, e in enumerate(events) if e[0] == "status")
        self.assertLess(final_index, stop_index)
        self.assertEqual(events[stop_index][1]["status"], "stopped")

    def test_two_inputs_are_mixed_by_capture_timestamp(self):
        service, _, _ = load_service()
        service.system_enabled = True
        service.stop_requested.set()
        service.system_blocks.append((10.05, np.full(1600, 0.25, dtype=np.float32)))
        mic = np.full(1600, 0.25, dtype=np.float32)
        result = service.mix_audio(10.0, mic, 0)
        np.testing.assert_allclose(result[:800], 0.25)
        np.testing.assert_allclose(result[800:], 0.5)
        result2 = service.mix_audio(10.1, mic, 0)
        np.testing.assert_allclose(result2[:800], 0.5)
        np.testing.assert_allclose(result2[800:], 0.25)

    def test_stable_updates_extend_the_same_utterance(self):
        service, _, _ = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service._publish_stream("final", {"text": "我们", "start": 0, "end": 1, "utterance": 0})
        service._publish_stream("final", {"text": "开会", "start": 1, "end": 2, "utterance": 0})
        self.assertEqual(len(service.transcript), 1)
        self.assertEqual(service.transcript[0]["text"], "我们开会")
        self.assertTrue(events[-1][1]["replace"])

    def test_sentences_in_one_continuous_utterance_get_separate_segments(self):
        service, _, _ = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service._publish_stream("final", {
            "text": "第一句。第二句？第三句", "start": 0, "end": 4, "utterance": 0,
            "words": [
                {"text": "第一句。", "start": 0, "end": 1},
                {"text": "第二句？", "start": 1.5, "end": 2.5},
                {"text": "第三句", "start": 3, "end": 4},
            ],
        })
        self.assertEqual([item["text"] for item in service.transcript], ["第一句。", "第二句？", "第三句"])
        self.assertEqual([item["timestamp"] for item in service.transcript], ["00:00:00", "00:00:01", "00:00:03"])
        self.assertEqual(len({item["segment_id"] for item in service.transcript}), 3)
        self.assertEqual([event[1].get("replace", False) for event in events], [False, False, False])

    def test_continuation_updates_only_current_sentence(self):
        service, _, _ = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service._publish_stream("final", {"text": "你好。世界", "start": 0, "end": 2, "utterance": 0})
        service._publish_stream("final", {"text": "和平。", "start": 2, "end": 3, "utterance": 0})
        self.assertEqual([item["text"] for item in service.transcript], ["你好。", "世界和平。"])
        self.assertTrue(events[-1][1]["replace"])
        self.assertEqual(events[-1][1]["segment_id"], service.transcript[-1]["segment_id"])

    def test_long_unpunctuated_speech_is_broken_into_readable_segments(self):
        service, _, _ = load_service()
        service.emit = lambda *args: None
        text = "这是连续讲话" * 50
        service._publish_stream("final", {"text": text, "start": 0, "end": 20, "utterance": 0})
        self.assertGreater(len(service.transcript), 1)
        self.assertEqual("".join(item["text"] for item in service.transcript), text)

    def test_decimal_and_repeated_punctuation_remain_intact(self):
        service, _, _ = load_service()
        service.emit = lambda *args: None
        service._publish_stream("final", {"text": "版本1.23。真的吗？！是的。", "start": 0, "end": 4, "utterance": 0})
        self.assertEqual([item["text"] for item in service.transcript], ["版本1.23。", "真的吗？！", "是的。"])

    def test_start_rejects_when_model_is_loading_or_not_ready(self):
        service, _, model = load_service()
        model.is_ready = False
        model.status = "loading"
        res = service.start()
        self.assertEqual(res["status"], "error")
        self.assertIn("加载中", res["message"])
        self.assertFalse(service.running)

    def test_export_transcript_supports_txt_md_srt_json_in_memory(self):
        import json
        service, _, model = load_service()
        model.model_name = "small"
        service.emit = lambda *args: None
        service._publish_stream("final", {
            "text": "第一句。第二句。",
            "start": 0.5,
            "end": 3.2,
            "utterance": 0,
            "words": [
                {"text": "第一句。", "start": 0.5, "end": 1.6},
                {"text": "第二句。", "start": 1.8, "end": 3.2},
            ],
        })

        txt, txt_type, txt_name = service.export_transcript("txt")
        self.assertIn("[00:00:00] 第一句。", txt)
        self.assertIn("text/plain", txt_type)
        self.assertTrue(txt_name.endswith(".txt"))

        md, md_type, md_name = service.export_transcript("md")
        self.assertIn("# WhisprRT", md)
        self.assertIn("第一句。", md)
        self.assertIn("text/markdown", md_type)
        self.assertTrue(md_name.endswith(".md"))

        srt, srt_type, srt_name = service.export_transcript("srt")
        self.assertIn("00:00:00,500 --> 00:00:01,600", srt)
        self.assertIn("00:00:01,800 --> 00:00:03,200", srt)
        self.assertIn("x-subrip", srt_type)
        self.assertTrue(srt_name.endswith(".srt"))

        raw_json, json_type, json_name = service.export_transcript("json")
        parsed = json.loads(raw_json)
        self.assertEqual(parsed["model"], "small")
        self.assertEqual(len(parsed["segments"]), 2)
        self.assertIn("application/json", json_type)
        self.assertTrue(json_name.endswith(".json"))

        bad = service.export_transcript("docx")
        self.assertEqual(bad["status"], "error")

    def test_microphone_callback_emits_audio_level(self):
        service, _, _ = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service.microphone_callback(
            np.full((1600, 1), 0.1, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=1.0),
            None,
        )
        level_events = [data for event, data in events if event == "audio_level"]
        self.assertEqual(len(level_events), 1)
        self.assertGreater(level_events[0]["mic"], 0.1)

    def test_dual_channel_speaker_inference_labels_me_and_system(self):
        service, _, _ = load_service()
        service.emit = lambda *args: None
        service.system_enabled = True
        # 0~1s 仅麦克风有声音 -> me；1~2s 仅系统音频有声音 -> system
        service._source_timeline.append((0.0, 1.0, 0.12, 0.001))
        service._source_timeline.append((1.0, 2.0, 0.001, 0.15))

        service._publish_stream("final", {
            "text": "我来说一下。", "start": 0.1, "end": 0.9, "utterance": 0,
            "words": [{"text": "我来说一下。", "start": 0.1, "end": 0.9}],
        })
        service._publish_stream("final", {
            "text": "收到没问题。", "start": 1.1, "end": 1.9, "utterance": 1,
            "words": [{"text": "收到没问题。", "start": 1.1, "end": 1.9}],
        })
        self.assertEqual([item["speaker"] for item in service.transcript], ["me", "system"])

        txt, _, _ = service.export_transcript("txt")
        self.assertIn("[我] 我来说一下。", txt)
        self.assertIn("[对方] 收到没问题。", txt)

    def test_pause_drops_incoming_audio_and_resume_restores_capture(self):
        service, _, _ = load_service()
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service.running = True
        service._active_started_at = 0.0
        self.assertEqual(service.pause()["status"], "paused")
        self.assertTrue(service.paused)

        # 暂停期间回调不应入队
        service.microphone_callback(
            np.full((1600, 1), 0.1, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=1.0),
            None,
        )
        self.assertTrue(service.q.empty())

        self.assertEqual(service.resume()["status"], "resumed")
        self.assertFalse(service.paused)
        service.microphone_callback(
            np.full((1600, 1), 0.1, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=2.0),
            None,
        )
        self.assertFalse(service.q.empty())

    def test_transcribe_audio_file_decodes_wav_and_saves_session(self):
        import io
        import wave
        from app.services.storage import StorageService

        service, _, model = load_service()
        storage = StorageService(db_path=":memory:")
        self.addCleanup(storage.close)
        service.storage = storage
        model.model_name = "small"
        events = []
        service.emit = lambda event, data: events.append((event, data))
        model.transcribe = lambda samples, language: ([
            types.SimpleNamespace(
                text="离线导入测试。",
                start=0.0,
                end=0.8,
                words=[{"word": "离线导入测试。", "start": 0.0, "end": 0.8}],
            )
        ], None)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes((np.zeros(16000, dtype=np.int16)).tobytes())

        res = service.transcribe_audio_file(buf.getvalue(), "meeting_demo.wav")
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["session_title"], "meeting_demo")
        self.assertEqual([item["text"] for item in service.transcript], ["离线导入测试。"])
        saved = storage.get_session(res["session_id"])
        self.assertEqual(saved["source"], "file")
        self.assertEqual(saved["segments"][0]["text"], "离线导入测试。")
        stages = [d["stage"] for e, d in events if e == "file_progress"]
        self.assertIn("decoding", stages)
        self.assertIn("done", stages)

    def test_live_audio_source_mute_keeps_other_channel_working(self):
        service, audio, _ = load_service()
        audio.system_device = 2
        events = []
        service.emit = lambda event, data: events.append((event, data))
        service.system_enabled = True
        service.stop_requested.set()

        # 关闭麦克风：回调仍推入静音块驱动时钟，电脑音频可独立混入并输出
        res = service.set_audio_sources(mic_enabled=False, system_enabled=True)
        self.assertEqual(res["status"], "success")
        self.assertFalse(service.mic_enabled)
        service.microphone_callback(
            np.full((1600, 1), 0.4, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=10.0),
            None,
        )
        start, mic_block, arrived = service.q.get_nowait()
        np.testing.assert_allclose(mic_block, 0.0)

        service.system_callback(
            np.full((1600, 1), 0.3, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=10.0),
            None,
        )
        mixed = service.mix_audio(start, mic_block, arrived)
        np.testing.assert_allclose(mixed, 0.3)

        # 关闭电脑音频：系统回调被丢弃，混音直接返回麦克风信号
        service.set_audio_sources(mic_enabled=True, system_enabled=False)
        service.system_callback(
            np.full((1600, 1), 0.5, dtype=np.float32),
            1600,
            types.SimpleNamespace(inputBufferAdcTime=11.0),
            None,
        )
        self.assertEqual(len(service.system_blocks), 0)
        mic_only = np.full(1600, 0.2, dtype=np.float32)
        np.testing.assert_allclose(service.mix_audio(11.0, mic_only, 0), 0.2)

    def test_enabling_system_audio_without_device_returns_error(self):
        service, audio, _ = load_service()
        audio.system_device = None
        res = service.set_audio_sources(system_enabled=True)
        self.assertEqual(res["status"], "error")
        self.assertFalse(res["has_system_device"])


if __name__ == "__main__":
    unittest.main()
