"""
配置模块，包含应用的所有配置参数
"""
import os

# 音频配置
SAMPLE_RATE = 16000
BLOCK_SIZE = 2000  # 125ms 音频块，兼顾延迟与回调效率
BUFFER_SECONDS = 3

# 模型配置
AVAILABLE_MODELS = {
    "tiny": "最小模型，速度最快，精度最低",
    "base": "基础模型，速度快，精度一般",
    "small": "小型模型，速度和精度平衡",
    "large-v3-turbo": "大型模型，精度高",
}
# 页面上的短名对应 MLX 权重。large-v3-turbo 与 OpenAI 原版同结构，用 Metal 计算。
MLX_REPOS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
}
DEFAULT_MODEL = os.getenv("WHISPRRT_MODEL", "large-v3-turbo")
if DEFAULT_MODEL not in AVAILABLE_MODELS:
    DEFAULT_MODEL = "large-v3-turbo"
DEFAULT_LANGUAGE = os.getenv("WHISPRRT_LANGUAGE", "zh")

# 反幻觉解码参数（传递给 Whisper 推理后端）
ANTI_HALLUCINATION_CONFIG = {
    "temperature": 0.0,  # 保持确定性
    "no_speech_threshold": 0.6,  # 无语音检测阈值
    "condition_on_previous_text": False,  # 不依赖前文，减少循环幻觉并提升速度
    "compression_ratio_threshold": 2.4,  # 压缩比阈值
    "log_prob_threshold": -1.0,  # 对数概率阈值
    # Whisper treats this as preceding transcript, not an instruction. A
    # generic instruction here can bias decoding into unrelated subtitles.
    "initial_prompt": None,
}

# 支持的导出格式
EXPORT_FORMATS = ("txt", "md", "srt", "json")

# 服务器配置：默认仅监听本机回环地址，避免局域网未授权访问麦克风与记录
HOST = os.getenv("WHISPRRT_HOST", "127.0.0.1")
PORT = int(os.getenv("WHISPRRT_PORT", "8000"))
