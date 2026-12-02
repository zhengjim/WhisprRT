import importlib.util
import unittest
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location('vad_under_test', Path(__file__).resolve().parents[1] / 'app/services/vad.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class VoiceDetectorTests(unittest.TestCase):
    def test_background_noise_does_not_trigger_voice(self):
        detector = module.VoiceActivityDetector()
        noise = np.random.default_rng(24).normal(0, .004, 16000 * 2).astype(np.float32)
        self.assertFalse(any(detector(noise[i:i + 2000]) for i in range(0, len(noise), 2000)))


if __name__ == '__main__':
    unittest.main()
