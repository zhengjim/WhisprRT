import importlib.util
import logging
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class DeviceTests(unittest.TestCase):
    def test_windows_vb_cable_is_available_as_system_audio(self):
        devices = [
            {"name": "Microphone", "max_input_channels": 1},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "max_input_channels": 2},
        ]
        sd = types.ModuleType("sounddevice")
        sd.query_devices = lambda index=None, kind=None: devices if index is None and kind is None else (
            devices[0] if kind == "input" else {"name": "Speakers"} if kind == "output" else devices[index]
        )
        modules = {name: types.ModuleType(name) for name in ("app", "app.core", "app.core.logging")}
        modules["app"].__path__ = []
        modules["app.core"].__path__ = []
        modules["app.core.logging"].logger = logging.getLogger("test-audio")
        modules["sounddevice"] = sd
        with patch.dict(sys.modules, modules):
            spec = importlib.util.spec_from_file_location("audio_under_test", Path(__file__).resolve().parents[1] / "app/services/audio.py")
            audio = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(audio)
            result = audio.audio_service.get_devices()
        self.assertEqual(result["system"], 1)
        self.assertTrue(result["devices"][1]["virtual"])
        self.assertFalse(result["devices"][0]["virtual"])


if __name__ == "__main__":
    unittest.main()
