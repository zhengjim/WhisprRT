"""
Whisper 模型服务。

在 Apple GPU 上用 MLX 推理。权重是 OpenAI large-v3-turbo 的 MLX 格式，
不是 Systran 的 CTranslate2 仓库。
"""
import numpy as np
import mlx_whisper
from app.core.logging import logger
from app.config import (
    ANTI_HALLUCINATION_CONFIG,
    DEFAULT_MODEL,
    MLX_REPOS,
    SAMPLE_RATE,
)


class Segment:
    """与原来 faster-whisper 分段对象兼容的结果"""

    def __init__(self, text, avg_logprob, start=0.0, end=0.0, words=None):
        self.text = text
        self.avg_logprob = avg_logprob
        self.start = start
        self.end = end
        self.words = words or []


class WhisperService:
    """Whisper 模型服务类"""

    def __init__(self):
        """初始化 Whisper 服务"""
        self.model_name = DEFAULT_MODEL
        self.repo_id = MLX_REPOS[DEFAULT_MODEL]
        self.load_model(DEFAULT_MODEL)

    def load_model(self, model_name):
        """
        加载指定的 MLX Whisper 模型。

        用一秒静音做一次推理，把权重拉进 GPU，避免第一句才开始下载。

        Args:
            model_name: 配置里的短名，例如 large-v3-turbo

        Returns:
            str: Hugging Face 仓库名
        """
        try:
            repo_id = MLX_REPOS[model_name]
            logger.info(f"正在加载模型: {repo_id}")
            self._run(
                np.zeros(SAMPLE_RATE, dtype=np.float32),
                "zh",
                repo_id,
            )
            self.model_name = model_name
            self.repo_id = repo_id
            logger.info(f"模型 {repo_id} 加载成功")
            return repo_id
        except Exception as e:
            logger.error(f"模型加载失败: {str(e)}")
            if model_name != DEFAULT_MODEL:
                logger.info(f"尝试加载默认模型: {DEFAULT_MODEL}")
                return self.load_model(DEFAULT_MODEL)
            raise

    def transcribe(self, audio_samples, language):
        """
        转写音频

        Args:
            audio_samples: 16 kHz 单声道 float32 波形
            language: 语言代码，auto 时由模型自己判断

        Returns:
            tuple: (segments, info) 转写结果和原始返回值
        """
        result = self._run(audio_samples, language, self.repo_id)
        segments = [
            Segment(
                seg.get("text", ""),
                float(seg.get("avg_logprob", -1.0)),
                float(seg.get("start", 0.0)),
                float(seg.get("end", 0.0)),
                seg.get("words", []),
            )
            for seg in result.get("segments", [])
        ]
        return segments, result

    def _run(self, audio_samples, language, repo_id):
        """按反幻觉配置调用 MLX"""
        config = ANTI_HALLUCINATION_CONFIG
        audio = np.ascontiguousarray(audio_samples, dtype=np.float32)
        spoken_language = None if language in ("auto", "", None) else language
        return mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=repo_id,
            language=spoken_language,
            temperature=config["temperature"],
            no_speech_threshold=config["no_speech_threshold"],
            condition_on_previous_text=config["condition_on_previous_text"],
            compression_ratio_threshold=config["compression_ratio_threshold"],
            logprob_threshold=config["log_prob_threshold"],
            initial_prompt=config["initial_prompt"],
            word_timestamps=True,
            verbose=None,
            fp16=True,
        )


# 创建全局 Whisper 服务实例
whisper_service = WhisperService()
