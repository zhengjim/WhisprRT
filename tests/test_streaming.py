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

    def test_final_decode_that_returns_no_text_preserves_previous_partial(self):
        engine, events, _ = self.make_engine([
            segment(("明天开会", 0.1, 0.9)),
            segment(),
        ])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["明天开会"])

    def test_later_decode_does_not_drop_a_visible_middle_passage(self):
        previous = segment(("开场。", .1, .7), ("中间重要内容。", .8, 1.6), ("最后一句。", 1.7, 2.2))
        skipped = segment(("开场。", .1, .7), ("最后一句。", 1.7, 2.2), ("结束。", 2.3, 2.9))
        engine, events, _ = self.make_engine([previous, skipped, skipped])
        engine.feed(np.full(200, .1, dtype=np.float32))
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        final = ''.join(d['text'] for k, d in events if k == 'final')
        self.assertEqual(final, '开场。中间重要内容。最后一句。结束。')

    def test_newer_correction_is_not_duplicated_as_missing_audio(self):
        previous = segment(("天气", .1, .4), ("很好", .4, .8))
        revised = segment(("天气", .1, .4), ("不好", .4, .8))
        engine, events, _ = self.make_engine([previous, revised, revised])
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'), '天气不好')

    def test_two_real_repetitions_are_not_collapsed_when_next_pass_skips_one(self):
        previous = segment(("对", .0, .3), ("对", .5, .8), ("继续", 1.0, 1.4))
        skipped = segment(("对", .0, .3), ("继续", 1.0, 1.4))
        engine, events, _ = self.make_engine([previous, skipped, skipped])
        engine.feed(np.full(200, .1, dtype=np.float32))
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'), '对对继续')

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

    def test_runaway_repetition_does_not_replace_real_words(self):
        runaway = segment(("请" * 30, 0.0, 0.6), ("问" * 80, 0.6, 1.1), ("明天开会", 1.1, 1.8))
        engine, events, _ = self.make_engine([runaway, runaway, runaway])
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        output = [d["text"] for k, d in events if k in ("final", "partial")]
        self.assertTrue(any("明天开会" in text for text in output))
        self.assertFalse(any("请" * 8 in text or "问" * 8 in text for text in output))

    def test_repeated_prefix_is_not_restored_after_it_becomes_hallucination(self):
        engine, events, _ = self.make_engine([
            segment(("请", 0, .3)), segment(("请请", 0, .6)),
            segment(("请" * 20, 0, .9)), segment(("请" * 30, 0, 1.2)),
        ])
        for _ in range(3):
            engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d["text"] for k, d in events if k == "final"], [])

    def test_runaway_phrase_is_filtered_without_removing_surrounding_speech(self):
        runaway = segment(("开会。", 0, .4), ("阅询，" * 12, .4, 1.2), ("明天见。", 1.2, 1.8))
        engine, events, _ = self.make_engine([runaway, runaway])
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'), '开会。明天见。')

    def test_short_repeated_phrase_is_kept(self):
        words = segment(("你好你好", 0, .8))
        engine, events, _ = self.make_engine([words, words])
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'), '你好你好')

    def test_background_noise_does_not_keep_the_model_running(self):
        calls = []
        engine = StreamingTranscriber(lambda audio: (calls.append(audio), None), lambda *a: None,
                                      sample_rate=100, step=1, voice_detector=lambda samples: False)
        for _ in range(40):
            engine.feed(np.full(100, 0.001, dtype=np.float32))
        self.assertFalse(calls)
        self.assertLessEqual(len(engine.audio), 100)

    def test_voice_detector_keeps_short_speech_and_flushes_it(self):
        results = [segment(("好", 0.1, 0.4))]
        calls, events = [], []
        def transcribe(audio):
            calls.append(audio.copy())
            return [results.pop(0)], None
        engine = StreamingTranscriber(transcribe, lambda k, d: events.append((k, d)),
                                      sample_rate=100, step=1, voice_detector=lambda samples: bool(np.max(samples) > .01))
        engine.feed(np.full(30, .1, dtype=np.float32))
        engine.feed(np.full(100, .001, dtype=np.float32))
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["好"])

    def test_detector_failure_falls_back_without_interrupting_recording(self):
        events = []
        def unavailable(_):
            raise RuntimeError("detector unavailable")
        engine = StreamingTranscriber(lambda audio: ([segment(("你好", 0.1, 0.6))], None),
                                      lambda k, d: events.append((k, d)), sample_rate=100,
                                      step=1, voice_detector=unavailable)
        engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertTrue(any(k == "notice" for k, _ in events))
        self.assertEqual([d["text"] for k, d in events if k == "final"], ["你好"])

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

    def test_long_recording_uses_bounded_windows_and_keeps_all_words(self):
        events, calls = [], []
        words = [(f"句{i}", i * 0.7, i * 0.7 + 0.3) for i in range(35)]
        engine = None
        def transcribe(audio):
            calls.append(len(audio))
            origin = engine.origin / engine.rate
            end = origin + len(audio) / engine.rate
            visible = [(text, start - origin, finish - origin)
                       for text, start, finish in words if start >= origin and finish <= end]
            return ([segment(*visible)] if visible else []), None
        engine = StreamingTranscriber(transcribe, lambda kind, data: events.append((kind, data)),
                                      sample_rate=100, step=1, max_window=8)
        for _ in range(26):
            engine.feed(np.full(100, .1, dtype=np.float32))
        engine.finish()
        self.assertLessEqual(max(calls), 800)
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'),
                         ''.join(text for text, _, _ in words))

    def test_stopping_with_backlog_processes_each_audio_window(self):
        events, calls = [], []
        words = [(f"句{i}", i * 1.0, i * 1.0 + .4) for i in range(18)]
        engine = None
        def transcribe(audio):
            calls.append(len(audio))
            origin = engine.origin / engine.rate
            end = origin + len(audio) / engine.rate
            visible = [(text, start-origin, finish-origin)
                       for text, start, finish in words if start >= origin and finish <= end]
            return ([segment(*visible)] if visible else []), None
        engine = StreamingTranscriber(transcribe, lambda kind, data: events.append((kind, data)),
                                      sample_rate=100, step=1, max_window=8)
        engine.feed(np.full(1900, .1, dtype=np.float32), defer=True)
        engine.finish()
        self.assertLessEqual(max(calls), 800)
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'),
                         ''.join(text for text, _, _ in words))

    def test_backlog_window_keeps_start_of_word_crossing_boundary(self):
        events, origins = [], []
        words = [('开始', .2, .8), ('跨界词', 6.8, 7.3), ('结尾', 9., 9.5)]
        engine = None
        def transcribe(audio):
            origin = engine.origin / engine.rate
            origins.append(origin)
            end = origin + len(audio) / engine.rate
            visible = [(text, start-origin, finish-origin)
                       for text, start, finish in words if start >= origin and finish <= end]
            return ([segment(*visible)] if visible else []), None
        engine = StreamingTranscriber(transcribe, lambda kind, data: events.append((kind, data)),
                                      sample_rate=100, max_window=8)
        engine.feed(np.full(1000, .1, dtype=np.float32), defer=True)
        engine.finish()
        self.assertLessEqual(origins[1], 6.8)
        self.assertEqual(''.join(d['text'] for k, d in events if k == 'final'), '开始跨界词结尾')

    def test_english_hallucination_and_word_loop_are_filtered(self):
        events = []
        hallucination_only = [
            segment(('Thank ', 0.0, 0.3), ('you ', 0.3, 0.5), ('for ', 0.5, 0.7), ('watching.', 0.7, 1.0))
        ]
        engine = StreamingTranscriber(
            lambda audio: (hallucination_only, None),
            lambda kind, data: events.append((kind, data)),
            sample_rate=100,
            step=1,
        )
        engine.feed(np.full(100, 0.1, dtype=np.float32))
        engine.finish()
        self.assertEqual([d['text'] for k, d in events if k == 'final'], [])

        mixed_events = []
        mixed = [
            segment(
                ('Hello ', 0.0, 0.3), ('world ', 0.3, 0.6),
                ('Please ', 0.6, 0.8), ('subscribe ', 0.8, 1.0),
                ('to ', 1.0, 1.1), ('my ', 1.1, 1.2), ('channel.', 1.2, 1.5),
            )
        ]
        mixed_engine = StreamingTranscriber(
            lambda audio: (mixed, None),
            lambda kind, data: mixed_events.append((kind, data)),
            sample_rate=100,
            step=1,
        )
        mixed_engine.feed(np.full(100, 0.1, dtype=np.float32))
        mixed_engine.finish()
        final_text = ''.join(d['text'] for k, d in mixed_events if k == 'final')
        self.assertIn('Hello world', final_text)
        self.assertNotIn('subscribe', final_text.lower())

        loop_events = []
        repeated = [(f'yeah ', i * 0.1, (i + 1) * 0.1) for i in range(8)]
        loop_engine = StreamingTranscriber(
            lambda audio: ([segment(('Real ', 0.0, 0.2), ('speech ', 0.2, 0.4), *repeated)], None),
            lambda kind, data: loop_events.append((kind, data)),
            sample_rate=100,
            step=1,
        )
        loop_engine.feed(np.full(100, 0.1, dtype=np.float32))
        loop_engine.finish()
        loop_text = ''.join(d['text'] for k, d in loop_events if k == 'final')
        self.assertIn('Real speech', loop_text)
        self.assertLess(loop_text.lower().count('yeah'), 6)


if __name__ == "__main__":
    unittest.main()
