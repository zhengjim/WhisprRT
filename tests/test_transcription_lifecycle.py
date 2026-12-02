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


if __name__ == "__main__":
    unittest.main()
