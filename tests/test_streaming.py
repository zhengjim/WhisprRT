import unittest
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

spec = importlib.util.spec_from_file_location(
    "streaming_under_test", Path(__file__).resolve().parents[1] / "app/services/streaming.py"
)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
StreamingTranscriber = module.StreamingTranscriber


def segment(*words):
    return SimpleNamespace(
        words=[{"word": text, "start": start, "end": end} for text, start, end in words],
        text="".join(w[0] for w in words), start=0, end=words[-1][2] if words else 0,
    )


class StreamingTests(unittest.TestCase):
    def make_engine(self, results, **kwargs):
        events = []
        calls = []

        def transcribe(audio):
            calls.append(audio.copy())
            return [results.pop(0)], None

        engine = StreamingTranscriber(transcribe, lambda kind, data: events.append((kind, data)),
                                      sample_rate=100, step=1, context=10, **kwargs)
        return engine, events, calls

    def test_revises_partial_and_commits_shared_prefix_without_duplicates(self):
        engine, events, _ = self.make_engine([
            segment(("我们", 0.1, 0.5), ("今", 0.5, 0.9)),
            segment(("我们", 0.1, 0.5), ("今天", 0.5, 1.2)),
            segment(("我们", 0.1, 0.5), ("今天", 0.5, 1.2), ("开会", 1.3, 1.8)),
            segment(("我们", 0.1, 0.5), ("今天", 0.5, 1.2), ("开会", 1.3, 1.8)),
        ])
        for _ in range(3):
            engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        finals = [data["text"] for kind, data in events if kind == "final"]
        self.assertEqual("".join(finals), "我们今天开会")
        self.assertTrue(any(kind == "partial" and data["text"] == "我们今" for kind, data in events))
        self.assertEqual(engine.partial, "")

    def test_short_final_is_not_filtered_and_tail_is_processed(self):
        engine, events, calls = self.make_engine([segment(("好", 0.0, 0.3))])
        engine.feed(np.full(35, 0.1, dtype=np.float32))
        self.assertEqual(len(calls), 0)
        engine.finish()
        self.assertEqual(len(calls[0]), 35)
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["好"])

    def test_silence_does_not_invoke_model_and_pause_finalizes(self):
        engine, events, calls = self.make_engine([segment(("对", 0.1, 0.4))])
        engine.feed(np.zeros(100, dtype=np.float32))
        self.assertFalse(calls)
        engine.feed(np.full(40, 0.1, dtype=np.float32))
        engine.feed(np.zeros(100, dtype=np.float32))
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["对"])
        self.assertEqual(engine.partial, "")

    def test_model_failure_does_not_discard_buffer(self):
        engine, _, _ = self.make_engine([])
        def fail(_audio):
            raise RuntimeError("inference failed")
        engine.transcribe = fail
        with self.assertRaises(RuntimeError):
            engine.feed(np.full(100, 0.1, dtype=np.float32))
        self.assertEqual(len(engine.audio), 100)
        self.assertTrue(engine.has_speech)

    def test_backlog_is_drained_before_decoding_without_losing_samples(self):
        engine, events, calls = self.make_engine([segment(("完整", 0.0, 2.5))])
        engine.feed(np.full(100, 0.1, dtype=np.float32), defer=True)
        engine.feed(np.full(100, 0.1, dtype=np.float32), defer=True)
        self.assertFalse(calls)
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0]), 300)
        self.assertEqual([d["text"] for k, d in events if k == "partial"], ["完整"])

    def test_known_hallucination_is_never_shown_or_committed(self):
        phrase = "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目"
        engine, events, _ = self.make_engine([
            segment(("请不吝点赞", 0.0, 0.8)),
            segment((phrase, 0.0, 1.8)),
            segment((phrase, 0.0, 2.0)),
        ])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        shown = [d["text"] for k, d in events if k in ("final", "partial")]
        self.assertFalse(any("请不吝" in text or "明镜" in text for text in shown))

    def test_hallucination_is_removed_without_deleting_adjacent_speech(self):
        engine, events, _ = self.make_engine([
            segment(("会议结束。请不吝点赞订阅转发打赏支持明镜与点点栏目明天见。", 0.0, 2.5)),
        ])
        engine.feed(np.full(60, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["会议结束。明天见。"])

    def test_genuine_short_phrase_is_preserved_on_finish(self):
        engine, events, _ = self.make_engine([
            segment(("请不吝点赞", 0.0, 0.8)),
            segment(("请不吝点赞", 0.0, 0.8)),
        ])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["请不吝点赞"])

    def test_hallucination_is_removed_across_word_boundaries(self):
        engine, events, _ = self.make_engine([segment(
            ("好的，", 0.0, 0.2), ("请不吝", 0.2, 0.5), ("点赞、订阅，", 0.5, 0.8),
            ("转发打赏", 0.8, 1.1), ("支持明镜与点点栏目", 1.1, 1.8), ("谢谢", 1.8, 2.0),
        )])
        engine.feed(np.full(60, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["好的，谢谢"])

    def test_withheld_prefix_reappears_when_real_speech_diverges(self):
        engine, events, _ = self.make_engine([
            segment(("请不吝", 0.0, 0.5)),
            segment(("请不吝赐教", 0.0, 1.5)),
            segment(("请不吝赐教", 0.0, 1.5)),
        ])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["请不吝赐教"])

    def test_adjacent_repeated_words_are_not_deduplicated(self):
        repeated = segment(("对", 0.1, 0.4), ("对", 0.5, 0.8))
        engine, events, _ = self.make_engine([repeated, repeated, repeated])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish() if engine.partial else None
        self.assertEqual("".join(d["text"] for k, d in events if k == "final"), "对对")

    def test_long_utterance_keeps_context_after_audio_buffer_moves(self):
        events = []
        words = [(f"词{i}", i * 0.7, i * 0.7 + 0.3) for i in range(35)]
        engine = None

        def transcribe(audio):
            origin = engine.origin / engine.rate
            end = origin + len(audio) / engine.rate
            visible = [(text, start - origin, finish - origin)
                       for text, start, finish in words if start >= origin and finish <= end]
            return ([segment(*visible)] if visible else []), None

        engine = StreamingTranscriber(transcribe, lambda kind, data: events.append((kind, data)),
                                      sample_rate=100, step=1)
        for _ in range(26):
            engine.feed(np.full(100, 0.1, dtype=np.float32))
        self.assertGreater(engine.origin, 0)
        engine.finish()
        self.assertEqual("".join(d["text"] for k, d in events if k == "final"),
                         "".join(text for text, _, _ in words))


if __name__ == "__main__":
    unittest.main()
