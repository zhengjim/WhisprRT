# Contributing to WhisprRT

感谢你对 WhisprRT 的关注与支持！欢迎通过提交 Issue、反馈使用场景或发起 Pull Request 共同完善本项目。

## 开发环境搭建

1. 确保本机已安装 **Python 3.13+**、[uv](https://docs.astral.sh/uv/getting-started/installation/) 与 **Node.js 20+**（用于运行前端单元测试）。
2. 克隆仓库并同步依赖：

```bash
git clone https://github.com/zhengjim/WhisprRT.git
cd WhisprRT
uv sync
```

3. 启动本地开发服务：

```bash
uv run whisprrt --open
```

## 项目结构

```text
app/
├── main.py                # FastAPI 应用入口与 CLI
├── config.py              # 全局配置与默认参数
├── core/logging.py        # 日志配置
├── models/schemas.py      # Pydantic 请求模型
├── api/
│   ├── router.py          # 路由注册
│   └── endpoints/         # audio / sessions / summary / transcription / websocket
└── services/
    ├── asr_backend.py     # MLX / faster-whisper 推理与模型缓存管理
    ├── audio.py           # 音频设备检测、采集与实时重采样
    ├── settings.py        # 本机配置持久化（~/.whisprrt/settings.json）
    ├── storage.py         # SQLite 历史会话库（~/.whisprrt/whisprrt.db）
    ├── streaming.py       # 滑动窗口流式解码与幻觉抑制
    ├── summary.py         # 本地 AI 会议纪要（OpenAI 兼容接口）
    ├── transcription.py   # 实时录音与离线文件转写编排
    └── vad.py             # 语音活动检测
templates/index.html       # 前端主页面
static/                    # app.css / app.js / favicon.svg
tests/                     # Python 与前端单元测试
```

## 编码规范

- 使用 **4 个空格缩进**，不使用 Tab；遵循 PEP 8。
- **严禁引入未在 `pyproject.toml` 声明的第三方依赖**，能用标准库解决的需求优先零依赖实现。
- 前端所有动态渲染文本必须使用 `textContent`（禁止用 `innerHTML` 拼接外部数据），避免 XSS 风险。
- 状态变更类接口统一使用 `POST` / `PATCH` / `DELETE`，不使用 `GET`。
- 保持默认隐私优先原则：不将用户语音或转写文本发送至任何未由用户主动配置的远端服务。

## 运行测试

提交代码前请务必确保全部后端与前端测试通过：

```bash
uv run python -m unittest discover -s tests -v
node --test tests/test_frontend_segments.js
```

## 提交 Pull Request

1. 从 `main` 分支拉取新的特性/修复分支（如 `feat/xxx` 或 `fix/xxx`）。
2. 为新增功能或 Bug 修复补充对应的单元测试。
3. 在 PR 描述中简要说明改动动机、方案与验证方式。
