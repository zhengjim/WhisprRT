import importlib.util
import logging
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.modules = {name: types.ModuleType(name) for name in
                        ("app", "app.core", "app.core.logging", "app.config", "faster_whisper", "faster_whisper.utils", "ctranslate2", "mlx_whisper")}
        for name in ("app", "app.core", "faster_whisper"):
            self.modules[name].__path__ = []
        self.modules["app.core.logging"].logger = logging.getLogger("test-backend")
        config = self.modules["app.config"]
        config.DEFAULT_MODEL = "large-v3-turbo"
        config.AVAILABLE_MODELS = ["tiny", "base", "small", "large-v3-turbo"]
        config.SAMPLE_RATE = 16000
        config.MLX_REPOS = {"large-v3-turbo": "mlx-community/whisper-large-v3-turbo", "small": "mlx-small"}
        config.ANTI_HALLUCINATION_CONFIG = {
            "temperature": 0.0, "no_speech_threshold": 0.6,
            "condition_on_previous_text": False, "compression_ratio_threshold": 2.4,
            "log_prob_threshold": -1.0, "initial_prompt": "中文",
        }
        self.patcher = patch.dict(sys.modules, self.modules)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        spec = importlib.util.spec_from_file_location("asr_backend_under_test", ROOT / "app/services/asr_backend.py")
        self.backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.backend)
        self.instances = []
        owner = self

        class FakeModel:
            def __init__(self, model, device, compute_type):
                self.model, self.device, self.compute_type = model, device, compute_type
                self.calls = []
                owner.instances.append(self)
            def transcribe(self, audio, **kwargs):
                self.calls.append(kwargs)
                word = types.SimpleNamespace(word="你好", start=0.1, end=0.7)
                seg = types.SimpleNamespace(text="你好", avg_logprob=-0.2, start=0.1, end=0.7, words=[word])
                return iter([seg]), {"language": kwargs["language"]}
        self.modules["faster_whisper"].WhisperModel = FakeModel
        from huggingface_hub.errors import LocalEntryNotFoundError
        def missing_cache(*args, **kwargs):
            if kwargs.get("local_files_only"):
                raise LocalEntryNotFoundError("not cached")
            return f"downloaded/{args[0]}"
        self.modules["faster_whisper.utils"].download_model = missing_cache
        self.modules["ctranslate2"].get_cuda_device_count = lambda: 0

    def test_apple_silicon_loads_mlx_only_and_uses_word_alignment(self):
        seen = []
        self.modules["mlx_whisper"].transcribe = lambda audio, **kw: seen.append(kw) or {"segments": []}
        with patch.object(self.backend, "_cached_mlx_path", return_value=None), \
             patch("huggingface_hub.snapshot_download", return_value="downloaded/mlx"):
            service = self.backend.WhisperService(system="Darwin", machine="arm64")
        self.assertEqual((service.backend, service.device), ("mlx", "metal"))
        service.transcribe(np.zeros(100), "auto")
        self.assertEqual(seen[-1]["path_or_hf_repo"], "downloaded/mlx")
        self.assertIsNone(seen[-1]["language"])
        self.assertTrue(seen[-1]["word_timestamps"])
        self.assertEqual(seen[-1]["sample_len"], 128)
        self.assertFalse(self.instances)

    def test_mlx_uses_complete_local_cache_without_network(self):
        seen = []
        self.modules["mlx_whisper"].transcribe = lambda audio, **kw: seen.append(kw) or {"segments": []}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "config.json").touch()
            (path / "weights.safetensors").touch()
            with patch("huggingface_hub.snapshot_download", return_value=str(path)) as download:
                service = self.backend.WhisperService(system="Darwin", machine="arm64")
                service.transcribe(np.zeros(100), "zh")
            download.assert_called_once_with(repo_id="mlx-community/whisper-large-v3-turbo", local_files_only=True)
            self.assertEqual(seen[0]["path_or_hf_repo"], str(path))
            self.assertEqual(seen[1]["path_or_hf_repo"], str(path))

    def test_mlx_downloads_when_cache_is_incomplete(self):
        seen = []
        self.modules["mlx_whisper"].transcribe = lambda audio, **kw: seen.append(kw) or {"segments": []}
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "config.json").touch()
            with patch("huggingface_hub.snapshot_download", return_value=temp):
                self.backend.WhisperService(system="Darwin", machine="arm64")
        self.assertEqual(seen[0]["path_or_hf_repo"], temp)

    def test_mlx_attempts_download_when_no_cache_exists(self):
        from huggingface_hub.errors import LocalEntryNotFoundError
        seen = []
        self.modules["mlx_whisper"].transcribe = lambda audio, **kw: seen.append(kw) or {"segments": []}
        def download(*args, **kwargs):
            if kwargs.get("local_files_only"):
                raise LocalEntryNotFoundError("not cached")
            return "downloaded/mlx"
        with patch("huggingface_hub.snapshot_download", side_effect=download):
            self.backend.WhisperService(system="Darwin", machine="arm64")
        self.assertEqual(seen[0]["path_or_hf_repo"], "downloaded/mlx")

    def test_windows_without_cuda_uses_cpu_and_normalises_words(self):
        service = self.backend.WhisperService(system="Windows", machine="AMD64")
        self.assertEqual((service.backend, service.device), ("faster-whisper", "cpu"))
        segments, _ = service.transcribe(np.zeros(100), "zh")
        self.assertEqual(segments[0].words, [{"word": "你好", "start": 0.1, "end": 0.7}])
        self.assertEqual(self.instances[0].compute_type, "int8")
        self.assertTrue(self.instances[0].calls[-1]["word_timestamps"])
        self.assertEqual(self.instances[0].calls[-1]["max_new_tokens"], 128)

    def test_windows_faster_whisper_uses_complete_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ("model.bin", "config.json", "tokenizer.json"):
                (Path(temp) / name).touch()
            self.modules["faster_whisper.utils"].download_model = lambda model, **kw: temp if kw.get("local_files_only") else self.fail("unexpected network")
            self.backend.WhisperService(system="Windows", machine="AMD64")
            self.assertEqual(self.instances[0].model, temp)

    def test_windows_faster_whisper_downloads_if_cache_incomplete(self):
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / "config.json").touch()
            self.modules["faster_whisper.utils"].download_model = lambda model, **kw: temp
            self.backend.WhisperService(system="Windows", machine="AMD64")
            self.assertEqual(self.instances[0].model, temp)

    def test_missing_mlx_model_download_failure_explains_how_to_prepare_it(self):
        with patch.object(self.backend, "_cached_mlx_path", return_value=None), \
             patch("huggingface_hub.snapshot_download", side_effect=OSError("connection refused")):
            with self.assertLogs("test-backend", level="INFO") as logs:
                with self.assertRaises(self.backend.ModelDownloadError) as raised:
                    self.backend.WhisperService(system="Darwin", machine="arm64")
        self.assertIn("首次使用需要联网", " ".join(logs.output))
        self.assertIn("mlx-community/whisper-large-v3-turbo", str(raised.exception))
        self.assertIn("connection refused", str(raised.exception))
        self.assertIn("README", str(raised.exception))

    def test_faster_download_failure_does_not_retry_on_cpu(self):
        self.modules["ctranslate2"].get_cuda_device_count = lambda: 1
        self.backend._cuda_libraries_available = lambda _: True
        calls = []
        def fail(model, **kwargs):
            calls.append(kwargs)
            if kwargs.get("local_files_only"):
                from huggingface_hub.errors import LocalEntryNotFoundError
                raise LocalEntryNotFoundError("not cached")
            raise OSError("offline")
        self.modules["faster_whisper.utils"].download_model = fail
        with self.assertRaises(self.backend.ModelDownloadError) as raised:
            self.backend.WhisperService(system="Windows", machine="AMD64")
        self.assertIn("large-v3-turbo", str(raised.exception))
        self.assertIn("offline", str(raised.exception))
        self.assertEqual(len(calls), 2)
        self.assertFalse(self.instances)

    def test_windows_cuda_load_failure_retries_cpu(self):
        self.modules["ctranslate2"].get_cuda_device_count = lambda: 1
        self.backend._cuda_libraries_available = lambda _: True
        fake = self.modules["faster_whisper"].WhisperModel
        def construct(model, device, compute_type):
            if device == "cuda":
                raise RuntimeError("CUDA missing")
            return fake(model, device, compute_type)
        self.modules["faster_whisper"].WhisperModel = construct
        service = self.backend.WhisperService(system="Windows", machine="AMD64")
        self.assertEqual(service.device, "cpu")
        self.assertEqual(self.instances[0].device, "cpu")

    def test_windows_cuda_missing_dll_uses_cpu_without_trying_gpu(self):
        self.modules["ctranslate2"].get_cuda_device_count = lambda: 1
        with patch.object(self.backend.ctypes, "WinDLL", side_effect=OSError("missing cudnn"), create=True):
            service = self.backend.WhisperService(system="Windows", machine="AMD64")
        self.assertEqual(service.device, "cpu")
        self.assertEqual([model.device for model in self.instances], ["cpu"])

    def test_windows_cuda_inference_failure_retries_same_audio_on_cpu(self):
        self.modules["ctranslate2"].get_cuda_device_count = lambda: 1
        self.backend._cuda_libraries_available = lambda _: True
        service = self.backend.WhisperService(system="Windows", machine="AMD64")
        self.assertEqual(service.device, "cuda")
        def fail(*args, **kwargs):
            raise RuntimeError("CUDA driver error")
        service.model.transcribe = fail
        segments, _ = service.transcribe(np.zeros(100), "zh")
        self.assertEqual(service.device, "cpu")
        self.assertEqual(segments[0].text, "你好")

    def test_failed_model_switch_preserves_previous_model(self):
        service = self.backend.WhisperService(system="Windows", machine="AMD64")
        previous = service.model
        self.modules["faster_whisper"].WhisperModel = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("load failed"))
        with self.assertRaises(RuntimeError):
            service.load_model("small")
        self.assertIs(service.model, previous)
        self.assertEqual(service.model_name, "large-v3-turbo")

    def test_intel_mac_and_linux_use_faster_whisper(self):
        for system, machine in (("Darwin", "x86_64"), ("Linux", "x86_64")):
            service = self.backend.WhisperService(system=system, machine=machine, preload=False)
            self.assertEqual(service.backend, "faster-whisper")
            self.assertEqual(service.status, "idle")
            self.assertFalse(service.is_ready)

    def test_transcribe_before_load_raises_clear_error(self):
        service = self.backend.WhisperService(system="Windows", machine="AMD64", preload=False)
        with self.assertRaises(RuntimeError):
            service.transcribe(np.zeros(100), "zh")

    def test_initial_load_failure_sets_error_status_and_preserves_error_message(self):
        self.modules["faster_whisper"].WhisperModel = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
        service = self.backend.WhisperService(system="Windows", machine="AMD64", preload=False)
        with self.assertRaises(RuntimeError):
            service.load_model("small")
        self.assertEqual(service.status, "error")
        self.assertFalse(service.is_ready)
        self.assertIn("boom", service.load_error)

    def test_hotwords_passed_as_initial_prompt_to_backends(self):
        captured = {}
        service = self.backend.WhisperService(system="Windows", machine="AMD64")
        orig_transcribe = service.model.transcribe

        def spy_transcribe(audio, **kwargs):
            captured["faster_kwargs"] = kwargs
            return orig_transcribe(audio, **kwargs)

        service.model.transcribe = spy_transcribe
        service.transcribe(np.zeros(100), "zh", hotwords="WhisprRT, Kubernetes")
        self.assertEqual(captured["faster_kwargs"]["initial_prompt"], "WhisprRT, Kubernetes")

        mlx_calls = []
        self.modules["mlx_whisper"].transcribe = lambda audio, **kw: mlx_calls.append(kw) or {"segments": []}
        with patch.object(self.backend, "_cached_mlx_path", return_value=None), \
             patch("huggingface_hub.snapshot_download", return_value="downloaded/mlx"):
            mlx_service = self.backend.WhisperService(system="Darwin", machine="arm64")
        mlx_service.transcribe(np.zeros(100), "zh", hotwords="WhisprRT, MLX")
        self.assertEqual(mlx_calls[-1]["initial_prompt"], "WhisprRT, MLX")

    def test_model_cache_list_and_safe_deletion(self):
        service = self.backend.WhisperService(system="Windows", machine="AMD64", preload=False)
        service.model_name = "small"
        service.status = "ready"
        service.model = object()
        with tempfile.TemporaryDirectory() as tmpdir:
            tiny_dir = Path(tmpdir) / "models--Systran--faster-whisper-tiny"
            tiny_dir.mkdir(parents=True)
            (tiny_dir / "model.bin").write_bytes(b"x" * 2048)

            small_dir = Path(tmpdir) / "models--Systran--faster-whisper-small"
            small_dir.mkdir(parents=True)
            (small_dir / "model.bin").write_bytes(b"y" * 4096)

            with patch.dict(os.environ, {"HF_HUB_CACHE": tmpdir}):
                items = {item["model"]: item for item in service.list_model_cache()}
                self.assertTrue(items["tiny"]["cached"])
                self.assertEqual(items["tiny"]["size_bytes"], 2048)
                self.assertFalse(items["tiny"]["active"])
                self.assertTrue(items["small"]["active"])
                self.assertFalse(items["base"]["cached"])

                with self.assertRaises(RuntimeError):
                    service.delete_model_cache("small")
                with self.assertRaises(ValueError):
                    service.delete_model_cache("nonexistent")

                result = service.delete_model_cache("tiny")
                self.assertTrue(result["deleted"])
                self.assertEqual(result["freed_bytes"], 2048)
                self.assertFalse(tiny_dir.exists())


if __name__ == "__main__":
    unittest.main()
