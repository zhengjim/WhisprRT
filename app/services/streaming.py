"""Rolling Whisper transcription with revisable and confirmed text."""

from dataclasses import dataclass
import time

import numpy as np


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    aligned: bool = True


# Whisper sometimes repeats this complete subtitle on silence/noise. Match the
# distinctive whole phrase, not common words such as “点赞” or “订阅”.
KNOWN_HALLUCINATIONS = ("请不吝点赞订阅转发打赏支持明镜与点点栏目",)


def suppress_hallucinations(words, final=False):
    """Remove a known phrase across model word boundaries and punctuation.

    A prefix is withheld only while it could still become the full phrase;
    unfinished or different real speech is returned when the utterance ends.
    """
    raw = "".join(word.text for word in words)
    indices = [i for i, char in enumerate(raw) if char.isalnum()]
    normal = "".join(raw[i] for i in indices)
    hidden = set()
    for phrase in KNOWN_HALLUCINATIONS:
        start = 0
        while True:
            at = normal.find(phrase, start)
            if at < 0:
                break
            hidden.update(range(indices[at], indices[at + len(phrase) - 1] + 1))
            start = at + len(phrase)
        if not final:
            # Do not flash the beginning of a known hallucination while the
            # model is still generating it. Restore it if the text diverges.
            for length in range(min(len(phrase) - 1, len(normal)), 2, -1):
                if normal.endswith(phrase[:length]):
                    hidden.update(range(indices[-length], len(raw)))
                    break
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


class StreamingTranscriber:
    """Keep audio until it has been recognised; never discard an unconfirmed tail."""

    def __init__(self, transcribe, publish, sample_rate=16000, step=1.25,
                 endpoint_silence=0.9, context=8.0):
        self.transcribe = transcribe
        self.publish = publish
        self.rate = sample_rate
        self.step_samples = int(step * sample_rate)
        self.endpoint_samples = int(endpoint_silence * sample_rate)
        self.context_samples = int(context * sample_rate)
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
        # Use a conservative energy gate only to schedule work, never to cut an
        # active utterance at its first quiet block.
        rms = float(np.sqrt(np.mean(samples * samples)))
        if rms >= 0.0002:
            self.has_speech = True
            self.quiet_samples = 0
        else:
            self.quiet_samples += len(samples)

        if not self.has_speech:
            # Silence before speech needs only a short pre-roll.
            keep = int(0.5 * self.rate)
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
            self.decode(final=True)
        elif self.new_samples >= self.step_samples:
            self.decode(final=False)

    def decode(self, final=False):
        if not len(self.audio) or not self.has_speech:
            return
        started = time.monotonic()
        segments, _ = self.transcribe(self.audio)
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

        words = suppress_hallucinations(words, final=final)
        words = [word for word in words if word.end > self.cursor + 0.02]
        accepted = 0
        if final:
            accepted = len(words)
        else:
            safe_end = (self.origin + len(self.audio)) / self.rate - 0.4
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
                                       "end": self.cursor, "utterance": self.utterance})
        remaining = words[accepted:]
        self.partial = self._text(remaining)
        self.previous = remaining
        self.publish("partial", {"text": self.partial})
        self.new_samples = 0
        elapsed = time.monotonic() - started
        self.publish("metrics", {"seconds": elapsed, "buffer_seconds": len(self.audio) / self.rate})

        if final:
            # Keep pre-roll from the pause for the next utterance.
            keep = min(len(self.audio), int(0.5 * self.rate))
            self.origin += len(self.audio) - keep
            self.audio = self.audio[-keep:] if keep else self.audio[:0]
            self.previous = []
            self.has_speech = False
            self.quiet_samples = 0
            self.warned = False
            self.utterance += 1
        elif accepted and len(self.audio) > 15 * self.rate:
            cut = max(0, int(self.cursor * self.rate) - self.origin - self.context_samples)
            if cut:
                self.audio = self.audio[cut:]
                self.origin += cut

        if len(self.audio) > 30 * self.rate and not self.warned:
            self.publish("notice", {"message": "转写正在追赶，未确认的音频仍在保留。"})
            self.warned = True

    def finish(self):
        self.decode(final=True)
