"""Lightweight local voice activity detection for microphone and system audio."""

import numpy as np


class VoiceActivityDetector:
    """Use the Silero model already bundled with faster-whisper.

    A short rolling context gives the model enough audio without retaining state
    across recordings. Only the newest frames decide whether speech is active.
    """

    def __init__(self, sample_rate=16000, threshold=0.30):
        if sample_rate != 16000:
            raise ValueError("语音检测需要 16 kHz 音频")
        from faster_whisper.vad import get_vad_model
        self.model = get_vad_model()
        self.rate = sample_rate
        self.threshold = threshold
        self.history = np.empty(0, dtype=np.float32)

    def __call__(self, samples):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not len(samples):
            return False
        self.history = np.concatenate((self.history, samples))[-self.rate:]
        padded = np.pad(self.history, (0, (-len(self.history)) % 512))
        probabilities = np.asarray(self.model(padded.reshape(1, -1))).reshape(-1)
        # Include one additional frame for model boundary/padding effects.
        recent = max(1, int(np.ceil(len(samples) / 512)) + 1)
        return bool(np.max(probabilities[-recent:]) >= self.threshold)
