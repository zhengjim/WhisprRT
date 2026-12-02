"""Platform-specific Whisper inference behind one streaming interface."""

import ctypes
import platform
from pathlib import Path

import numpy as np

from app.config import ANTI_HALLUCINATION_CONFIG, DEFAULT_MODEL, MLX_REPOS, SAMPLE_RATE
from app.core.logging import logger


def _cached_mlx_path(repo_id):
    """Resolve only a complete local snapshot, without contacting the Hub."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        path = Path(snapshot_download(repo_id=repo_id, local_files_only=True))
    except LocalEntryNotFoundError:
        return None
    if (path / "config.json").is_file() and any(
        (path / name).is_file() for name in ("weights.safetensors", "weights.npz")
    ):
        return str(path)
    logger.warning("本地 MLX 模型缓存不完整，需要联网补全: %s", repo_id)
    return None


def _cached_faster_path(model_name):
    """Avoid a network check when the CTranslate2 model is already cached."""
    from faster_whisper.utils import download_model
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        path = Path(download_model(model_name, local_files_only=True))
    except LocalEntryNotFoundError:
        return None
    if all((path / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
        return str(path)
    logger.warning("本地 faster-whisper 模型缓存不完整，需要联网补全: %s", model_name)
    return None


class Segment:
    """Backend-independent segment with word-level alignment."""

    def __init__(self, text, avg_logprob, start=0.0, end=0.0, words=None):
        self.text = text
        self.avg_logprob = avg_logprob
        self.start = start
        self.end = end
        self.words = words or []


def _cuda_libraries_available(system):
    """Check Windows DLLs before CTranslate2 attempts to load CUDA kernels."""
    if system != "Windows":
        return True
    try:
        for name in ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn64_9.dll"):
            ctypes.WinDLL(name, winmode=0)
        return True
    except OSError as exc:
        logger.warning("CUDA 运行库不可用，将使用 CPU: %s", exc)
        return False


class WhisperService:
    def __init__(self, system=None, machine=None, preload=True):
        self.system = system or platform.system()
        self.machine = (machine or platform.machine()).lower()
        self.backend = "mlx" if self.system == "Darwin" and self.machine in ("arm64", "aarch64") else "faster-whisper"
        self.device = "metal" if self.backend == "mlx" else "cpu"
        self.model_name = DEFAULT_MODEL
        self.repo_id = None
        self.model = None
        if preload:
            self.load_model(DEFAULT_MODEL)

    def _cuda_available(self):
        try:
            import ctranslate2
            return ctranslate2.get_cuda_device_count() > 0 and _cuda_libraries_available(self.system)
        except (ImportError, OSError, RuntimeError) as exc:
            logger.warning("无法检测 CUDA，将使用 CPU: %s", exc)
            return False

    def _load_faster(self, model_name, device):
        from faster_whisper import WhisperModel
        model_path = _cached_faster_path(model_name) or model_name
        model = WhisperModel(model_path, device=device,
                             compute_type="float16" if device == "cuda" else "int8")
        # CTranslate2's generator does work on iteration, so consume it here to
        # detect unavailable CUDA runtimes before reporting successful startup.
        segments, _ = self._transcribe_faster(model, np.zeros(SAMPLE_RATE, dtype=np.float32), "zh")
        list(segments)
        return model

    def load_model(self, model_name):
        """Load and warm the selected model; preserve the previous one on failure."""
        if model_name not in MLX_REPOS:
            raise ValueError(f"不支持的模型: {model_name}")
        if self.backend == "mlx":
            repo_id = MLX_REPOS[model_name]
            logger.info("正在加载 MLX 模型: %s", repo_id)
            model_path = _cached_mlx_path(repo_id) or repo_id
            if model_path != repo_id:
                logger.info("使用已下载的本地模型缓存: %s", model_path)
            self._run_mlx(np.zeros(SAMPLE_RATE, dtype=np.float32), "zh", model_path)
            self.repo_id = model_path
            self.model_name = model_name
            return repo_id

        device = "cuda" if self._cuda_available() else "cpu"
        logger.info("正在加载 faster-whisper 模型: %s，设备: %s", model_name, device)
        try:
            model = self._load_faster(model_name, device)
        except Exception as exc:
            if device != "cuda":
                raise
            logger.warning("CUDA 模型加载失败，将使用 CPU: %s", exc)
            device = "cpu"
            model = self._load_faster(model_name, device)
        self.model, self.device, self.model_name = model, device, model_name
        self.repo_id = model_name
        logger.info("模型加载完成: %s (%s)", model_name, device)
        return model_name

    def _transcribe_faster(self, model, audio, language):
        config = ANTI_HALLUCINATION_CONFIG
        return model.transcribe(
            audio, language=None if language in ("auto", "", None) else language,
            beam_size=1, best_of=1, temperature=config["temperature"],
            no_speech_threshold=config["no_speech_threshold"],
            condition_on_previous_text=config["condition_on_previous_text"],
            compression_ratio_threshold=config["compression_ratio_threshold"],
            log_prob_threshold=config["log_prob_threshold"],
            initial_prompt=config["initial_prompt"], word_timestamps=True,
            vad_filter=False, max_new_tokens=128,
        )

    @staticmethod
    def _normalise_faster(segments):
        return [Segment(
            seg.text, float(seg.avg_logprob), float(seg.start), float(seg.end),
            [{"word": word.word, "start": float(word.start), "end": float(word.end)}
             for word in (seg.words or [])],
        ) for seg in segments]

    def transcribe(self, audio_samples, language):
        audio = np.ascontiguousarray(audio_samples, dtype=np.float32)
        if self.backend == "mlx":
            result = self._run_mlx(audio, language, self.repo_id)
            return [Segment(seg.get("text", ""), float(seg.get("avg_logprob", -1.0)),
                            float(seg.get("start", 0.0)), float(seg.get("end", 0.0)),
                            seg.get("words", [])) for seg in result.get("segments", [])], result
        try:
            segments, info = self._transcribe_faster(self.model, audio, language)
            return self._normalise_faster(segments), info
        except (RuntimeError, OSError) as exc:
            if self.device != "cuda" or not any(
                term in str(exc).lower() for term in ("cuda", "cublas", "cudnn", "nvidia")
            ):
                raise
            logger.warning("CUDA 推理失败，切换到 CPU 并重试: %s", exc)
            model = self._load_faster(self.model_name, "cpu")
            self.model, self.device = model, "cpu"
            segments, info = self._transcribe_faster(model, audio, language)
            return self._normalise_faster(segments), info

    @staticmethod
    def _run_mlx(audio, language, repo_id):
        import mlx_whisper
        config = ANTI_HALLUCINATION_CONFIG
        return mlx_whisper.transcribe(
            np.ascontiguousarray(audio, dtype=np.float32), path_or_hf_repo=repo_id,
            language=None if language in ("auto", "", None) else language,
            temperature=config["temperature"], no_speech_threshold=config["no_speech_threshold"],
            condition_on_previous_text=config["condition_on_previous_text"],
            compression_ratio_threshold=config["compression_ratio_threshold"],
            logprob_threshold=config["log_prob_threshold"], initial_prompt=config["initial_prompt"],
            word_timestamps=True, verbose=None, fp16=True, sample_len=128,
        )
