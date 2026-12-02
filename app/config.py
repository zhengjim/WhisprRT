"""
配置模块，包含应用的所有配置参数
"""

# 音频配置
SAMPLE_RATE = 16000
BLOCK_SIZE = 2000  # 从4000减少到2000，减少音频块延迟
BUFFER_SECONDS = 3  # 从5秒减少到3秒，这是最大的延迟优化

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
DEFAULT_MODEL = "large-v3-turbo"
DEFAULT_LANGUAGE = "zh"

# 反幻觉配置 - 速度优化
ANTI_HALLUCINATION_CONFIG = {
    "temperature": 0.0,  # 保持确定性
    "no_speech_threshold": 0.6,  # 保持无语音检测
    "condition_on_previous_text": False,  # 不依赖前文，提升速度
    "compression_ratio_threshold": 2.4,  # 保持压缩比阈值
    "log_prob_threshold": -1.0,  # 保持对数概率阈值
    # Whisper treats this as preceding transcript, not an instruction. A
    # generic instruction here can bias decoding into unrelated subtitles.
    "initial_prompt": None,
    # 音频检测阈值 - 更宽松以减少处理时间
    "energy_threshold": 0.015,  # 从0.02降低到0.015
    "confidence_threshold": 0.5,  # 从0.6降低到0.5，接受更多结果
    "silence_threshold": 0.01,  # 从0.005放宽到0.01
    "zcr_threshold": 0.15,  # 从0.1放宽到0.15
}

# 幻觉内容检测模式
HALLUCINATION_PATTERNS = [
    r"优优独播剧场",
    r"YoYo Television Series Exclusive",
    r"请不吝点赞",
    r"订阅.*转发.*打赏",
    r"明镜与点点栏目",
    r"支持明镜",
    r"明镜.*栏目",
    r"独播剧场",
    r"点赞.*订阅",
    r"转发.*打赏",
    r"YoYo.*Television",
    r"Series.*Exclusive",
    r"网友们.*支持",
    r"感谢.*观看",
    r"关注.*频道"
]

# 服务器配置
HOST = "0.0.0.0"
PORT = 5444
