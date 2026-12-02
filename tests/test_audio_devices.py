import importlib.util
import logging
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np


def _load_audio_module(devices, input_stream_cls=None):
    sd = types.ModuleType("sounddevice")
    sd.query_devices = lambda index=None, kind=None: devices if index is None and kind is None else (
        devices[0] if kind == "input" else {"name": "Speakers"} if kind == "output" else devices[index]
    )
    if input_stream_cls is not None:
        sd.InputStream = input_stream_cls
    modules = {name: types.ModuleType(name) for name in ("app", "app.core", "app.core.logging")}
    modules["app"].__path__ = []
    modules["app.core"].__path__ = []
    modules["app.core.logging"].logger = logging.getLogger("test-audio")
    modules["sounddevice"] = sd
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location(
            "audio_under_test", Path(__file__).resolve().parents[1] / "app/services/audio.py"
        )
        audio = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audio)
    return audio, sd


class DeviceTests(unittest.TestCase):
    def test_windows_vb_cable_is_available_as_system_audio(self):
        devices = [
            {"name": "Microphone", "max_input_channels": 1},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "max_input_channels": 2},
        ]
        audio, _ = _load_audio_module(devices)
        result = audio.audio_service.get_devices()
        self.assertEqual(result["system"], 1)
        self.assertTrue(result["devices"][1]["virtual"])
        self.assertFalse(result["devices"][0]["virtual"])

    def test_create_input_stream_falls_back_and_resamples_from_native_rate(self):
        devices = [
            {"name": "USB Mic", "max_input_channels": 2, "default_samplerate": 48000.0},
        ]
        opened = []

        class FakeInputStream:
            def __init__(self, **kwargs):
                if kwargs["samplerate"] == 16000:
                    raise RuntimeError("Invalid sample rate")
                opened.append(kwargs)

        audio, _ = _load_audio_module(devices, FakeInputStream)
        received = []
        audio.audio_service.create_input_stream(
            samplerate=16000,
            channels=2,
            dtype="float32",
            callback=lambda data, frames, time_info, status: received.append((data.shape, frames)),
            blocksize=2000,
            device=0,
        )
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0]["samplerate"], 48000)
        self.assertEqual(opened[0]["blocksize"], 6000)

        # 模拟 48kHz 立体声回调，应自动重采样为 16kHz（2000 帧，2 声道）
        fake_in = np.ones((6000, 2), dtype=np.float32) * 0.5
        opened[0]["callback"](fake_in, 6000, None, None)
        self.assertEqual(received, [((2000, 2), 2000)])

    def test_resample_audio_preserves_dc_signal_across_channels(self):
        devices = [{"name": "Mic", "max_input_channels": 1}]
        audio, _ = _load_audio_module(devices)
        stereo = np.stack([np.full(4800, 0.25, dtype=np.float32), np.full(4800, -0.5, dtype=np.float32)], axis=1)
        out = audio.resample_audio(stereo, 48000, 16000)
        self.assertEqual(out.shape, (1600, 2))
        np.testing.assert_allclose(out[:, 0], 0.25, atol=1e-5)
        np.testing.assert_allclose(out[:, 1], -0.5, atol=1e-5)


if __name__ == "__main__":
    unittest.main()
