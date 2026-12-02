"""Rolling Whisper transcription with revisable and confirmed text."""

from dataclasses import dataclass
import re
import time

import numpy as np


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    aligned: bool = True


# Whisper sometimes repeats these complete subtitles on silence/noise. Match
# distinctive whole phrases (normalized without spaces/punctuation, lowercased),
# not common short words such as “点赞” or “thank you”.
KNOWN_HALLUCINATIONS = (
    "请不吝点赞订阅转发打赏支持明镜与点点栏目",
    "thankyouforwatching",
    "thanksforwatching",
    "thanksforwatchingeveryone",
    "pleasesubscribetomychannel",
    "subtitlesbytheamaraorgcommunity",
)


def suppress_hallucinations(words, final=False):
    """Remove known subtitle hallucinations and runaway loops across word boundaries.

    A prefix is withheld only while it could still become a full hallucination
    phrase; unfinished or different real speech is returned when the utterance ends.
    """
    raw = "".join(word.text for word in words)
    indices = [i for i, char in enumerate(raw) if char.isalnum()]
    normal = "".join(raw[i] for i in indices)
    normal_lower = normal.casefold()
    hidden = set()
    for phrase in KNOWN_HALLUCINATIONS:
        phrase_lower = phrase.casefold()
        start = 0
        while True:
            at = normal_lower.find(phrase_lower, start)
            if at < 0:
                break
            hidden.update(range(indices[at], indices[at + len(phrase_lower) - 1] + 1))
            end = indices[at + len(phrase_lower) - 1] + 1
            while end < len(raw) and raw[end] in '.!?,，。！？ ':
                hidden.add(end)
                end += 1
            start = at + len(phrase_lower)
        if not final:
            # Do not flash the beginning of a known hallucination while the
            # model is still generating it. Restore it if the text diverges.
            min_prefix = 6 if phrase_lower.isascii() else 3
            for length in range(min(len(phrase_lower) - 1, len(normal_lower)), min_prefix - 1, -1):
                if normal_lower.endswith(phrase_lower[:length]):
                    hidden.update(range(indices[-length], len(raw)))
                    break
    # Whisper can loop on a single Chinese character or English word for many
    # tokens. Keep ordinary repetitions (e.g. “对对” or “yes yes”), but suppress
    # extreme runs while retaining unrelated speech before and after them.
    for match in re.finditer(r'([\u3400-\u9fff])\1{7,}', normal):
        hidden.update(range(indices[match.start()], indices[match.end() - 1] + 1))
    for match in re.finditer(r'([\u3400-\u9fff]{2,8}?)\1{4,}', normal):
        hidden.update(range(indices[match.start()], indices[match.end() - 1] + 1))
        end = indices[match.end() - 1] + 1
        while end < len(raw) and raw[end] in '，,、 ':
            hidden.add(end)
            end += 1
    for match in re.finditer(r'(?i)\b([a-z]{1,16})(?:[\s,.-]+\1){5,}\b', raw):
        hidden.update(range(match.start(), match.end()))
    if not final:
        pending = re.search(r'([\u3400-\u9fff])\1{2,}$', normal)
        if pending:
            hidden.update(range(indices[pending.start()], len(raw)))
        pending_phrase = re.search(r'([\u3400-\u9fff]{2,8}?)\1{2,}$', normal)
        if pending_phrase:
            hidden.update(range(indices[pending_phrase.start()], len(raw)))
    if not hidden:
        return words

    result = []
    offset = 0
    for word in words:
        text = word.text
        keep = [i for i in range(len(text)) if offset + i not in hidden]
        if len(keep) == len(text):
            result.append(word)
        elif keep:
            # If a token spans both the phrase and real speech, retain each
            # surrounding fragment and wait until final before committing it.
            groups = []
            for i in keep:
                if not groups or i != groups[-1][-1] + 1:
                    groups.append([i])
                else:
                    groups[-1].append(i)
            duration = max(0.0, word.end - word.start)
            for group in groups:
                first, last = group[0], group[-1] + 1
                result.append(Word(text[first:last],
                                   word.start + duration * first / len(text),
                                   word.start + duration * last / len(text), False))
        offset += len(text)
    return result


def preserve_uncovered_words(previous, current):
    """Keep tentative speech when the next pass skips its time interval.

    Corrections over the same audio replace the old hypothesis. Only words in
    an uncovered gap are retained; matching words are not duplicated.
    """
    if not previous or not current:
        return current

    def clean(text):
        return "".join(char.casefold() for char in text if char.isalnum())

    candidates = sorted(
        (abs(old.start - new.start), old_index, new_index)
        for old_index, old in enumerate(previous)
        for new_index, new in enumerate(current)
        if clean(old.text) and clean(old.text) == clean(new.text)
        and abs(old.start - new.start) <= .8
    )
    matched_old, matched_new = set(), set()
    for _, old_index, new_index in candidates:
        if old_index not in matched_old and new_index not in matched_new:
            matched_old.add(old_index)
            matched_new.add(new_index)

    kept = []
    for index, old in enumerate(previous):
        content = clean(old.text)
        if not content or index in matched_old:
            continue
        duration = max(old.end - old.start, .02)
        overlap = 0.0
        for new in current:
            start = max(old.start, new.start - .12)
            end = min(old.end, new.end + .12)
            overlap += max(0.0, end - start)
        if overlap < min(.15, duration * .5):
            kept.append(old)
    if not kept:
        return current
    return sorted(current + kept, key=lambda word: (word.start, word.end))


class StreamingTranscriber:
    """Transcribe overlapping windows while retaining the unprocessed tail."""

    def __init__(self, transcribe, publish, sample_rate=16000, step=1.25,
                 endpoint_silence=0.9, context=4.0, voice_detector=None, max_window=8.0):
        self.transcribe = transcribe
        self.publish = publish
        self.rate = sample_rate
        self.step_samples = int(step * sample_rate)
        self.endpoint_samples = int(endpoint_silence * sample_rate)
        self.context_samples = int(context * sample_rate)
        self.max_window_samples = int(max_window * sample_rate)
        if self.max_window_samples <= sample_rate:
            raise ValueError("max_window must be greater than one second")
        self.voice_detector = voice_detector
        self.audio = np.empty(0, dtype=np.float32)
        self.origin = 0
        self.cursor = -1.0
        self.previous = []
        self.new_samples = 0
        self.quiet_samples = 0
        self.has_speech = False
        self.partial = ""
        self.warned = False
        self.utterance = 0

    @staticmethod
    def _text(words):
        return "".join(word.text for word in words).strip()

    def feed(self, samples, defer=False):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not samples.size:
            return
        self.audio = np.concatenate((self.audio, samples))
        self.new_samples += len(samples)
        # A VAD distinguishes background noise from speech. Retain the RMS
        # fallback if the detector is unavailable on a particular machine.
        if self.voice_detector is not None:
            try:
                speech = self.voice_detector(samples)
            except Exception:
                self.voice_detector = None
                self.publish("notice", {"message": "语音检测中断，已切换为基础音量检测。"})
                speech = float(np.sqrt(np.mean(samples * samples))) >= 0.0002
        else:
            speech = float(np.sqrt(np.mean(samples * samples))) >= 0.0002
        if speech:
            self.has_speech = True
            self.quiet_samples = 0
        else:
            self.quiet_samples += len(samples)

        if not self.has_speech:
            # Silence before speech needs only a short pre-roll.
            keep = int(0.8 * self.rate)
            if len(self.audio) > keep:
                cut = len(self.audio) - keep
                self.audio = self.audio[cut:]
                self.origin += cut
            self.new_samples = 0
            return

        # When capture is ahead of inference, drain queued samples before the
        # next decode instead of repeatedly decoding stale, short windows.
        if defer:
            return
        if self.quiet_samples >= self.endpoint_samples:
            self.finish()
        elif self.new_samples >= self.step_samples:
            self.decode(final=len(self.audio) > self.max_window_samples + self.step_samples)

    def decode(self, final=False):
        if not len(self.audio) or not self.has_speech:
            return
        started = time.monotonic()
        window = self.audio[:self.max_window_samples]
        more_audio = len(self.audio) > len(window)
        segments, _ = self.transcribe(window)
        offset = self.origin / self.rate
        words = []
        for segment in segments:
            if segment.words:
                for item in segment.words:
                    text = item.get("word", "")
                    if text:
                        words.append(Word(text, offset + float(item["start"]),
                                          offset + float(item["end"])))
            elif segment.text.strip():
                # No alignment: display the segment but only commit on final.
                words.append(Word(segment.text, offset + segment.start,
                                  offset + segment.end, False))

        raw_words = words
        words = suppress_hallucinations(words, final=final)
        words = [word for word in words if word.end > self.cursor + 0.02]
        words = preserve_uncovered_words(self.previous, words)
        words = suppress_hallucinations(words, final=final and not more_audio)
        # A later Whisper pass can unexpectedly return only already-confirmed
        # audio. Keep the last tentative result rather than silently losing it.
        if not words and self.previous:
            raw_text = "".join(char for word in raw_words for char in word.text if char.isalnum())
            repeated = {match.group(1) for match in re.finditer(r'([\u3400-\u9fff]{1,8}?)\1{4,}', raw_text)}
            previous_text = "".join(char for word in self.previous for char in word.text if char.isalnum())
            # Do not revive an earlier short prefix once it is clear that the
            # same character has turned into a runaway model loop.
            if not previous_text or not any(previous_text in unit * (len(previous_text) + 1) for unit in repeated):
                words = self.previous
        accepted = 0
        if final:
            if more_audio:
                boundary = (self.origin + len(window) - self.rate) / self.rate
                for word in words:
                    if word.end > boundary:
                        break
                    accepted += 1
            else:
                accepted = len(words)
        else:
            safe_end = (self.origin + len(window)) / self.rate - 0.4
            for old, new in zip(self.previous, words):
                if (not old.aligned or not new.aligned
                        or old.text.strip() != new.text.strip()
                        or abs(old.end - new.end) > 0.8 or new.end > safe_end):
                    break
                accepted += 1
            # Chinese words can be split into individual characters. Keep the
            # last two matching units tentative so a changed suffix cannot
            # commit only the first half of a word such as “方案”.
            accepted = max(0, accepted - 2)

        if accepted:
            confirmed = words[:accepted]
            text = self._text(confirmed)
            self.cursor = max(self.cursor, confirmed[-1].end)
            if text:
                self.publish("final", {"text": text, "start": confirmed[0].start,
                                       "end": self.cursor, "utterance": self.utterance,
                                       "words": [{"text": word.text, "start": word.start,
                                                  "end": word.end} for word in confirmed]})
        remaining = words[accepted:]
        self.partial = self._text(remaining)
        self.previous = remaining
        self.publish("partial", {"text": self.partial})
        self.new_samples = 0
        elapsed = time.monotonic() - started
        self.publish("metrics", {"seconds": elapsed, "buffer_seconds": len(self.audio) / self.rate})

        if final and more_audio:
            # Overlap successive windows by one second. Keep the unprocessed
            # tail, including any queued audio, rather than dropping it on stop.
            cut = len(window) - self.rate
            if remaining:
                # A word crossing the boundary needs its beginning as well as
                # its end on the next pass.
                before_word = int((remaining[0].start - .1) * self.rate) - self.origin
                if before_word > 0:
                    cut = min(cut, before_word)
            self.audio = self.audio[cut:]
            self.origin += cut
        elif final:
            # Keep pre-roll from the pause for the next utterance.
            keep = min(len(self.audio), int(0.5 * self.rate))
            self.origin += len(self.audio) - keep
            self.audio = self.audio[-keep:] if keep else self.audio[:0]
            self.previous = []
            self.has_speech = False
            self.quiet_samples = 0
            self.warned = False
            self.utterance += 1
        elif accepted and len(self.audio) > 8 * self.rate:
            cut = max(0, int(self.cursor * self.rate) - self.origin - self.context_samples)
            if cut:
                self.audio = self.audio[cut:]
                self.origin += cut

        if len(self.audio) > 30 * self.rate and not self.warned:
            self.publish("notice", {"message": "转写正在追赶，未确认的音频仍在保留。"})
            self.warned = True

    def finish(self):
        while self.has_speech and len(self.audio) > self.max_window_samples:
            self.decode(final=True)
        self.decode(final=True)
