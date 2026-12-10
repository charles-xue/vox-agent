# 实时语音对话代理（voice-agent）

基于 Python 3.11+ 与 `livekit-agents` 构建的全双工实时语音 Worker。自动监听并加入 LiveKit 新房间，解析 Room Metadata 中的外呼话术配置（`systemPrompt` 与 `greeting`），串联 **本地 Silero VAD + 流式 ASR + 流式 LLM + 流式 TTS** 管道，支持用户中途插话打断（Barge-in）、实时双向字幕（`lk.transcription`）同步以及全链路延迟可观测日志输出。

## 模块结构

```text
apps/voice-agent/
├── pyproject.toml
├── uv.lock
├── README.md
├── src/
│   └── voice_agent/
│       ├── main.py              # Worker 启动入口、加载根 .env 并注册到 LiveKit
│       ├── entrypoint.py        # 房间连接、呼叫端就绪等待、会话启动与开场白播报
│       ├── metadata_parser.py   # 解析 Room Metadata JSON，异常/缺省时回退默认话术
│       ├── pipeline_factory.py  # 按环境变量组装 Silero VAD + 多供应商流式 ASR/LLM/TTS
│       ├── speech_agent.py      # 按标点将流式回复逐段提交给 TTS
│       └── telemetry.py         # 订阅 VAD/ASR/LLM/TTS/Barge-in 事件并输出耗时日志
└── tests/
    ├── test_metadata_parser.py
    ├── test_pipeline_and_telemetry.py
    └── test_speech_agent.py
```

## 多供应商配置

服务启动时自动读取仓库根目录 `.env`（不会覆盖当前终端已显式导出的同名环境变量），并将 `LIVEKIT_WS_URL` 自动映射为 `LIVEKIT_URL`（默认 `ws://127.0.0.1:7880`）。

通过 `VOICE_AGENT_PROVIDER` 一键切换整套供应商预设，也可通过 `VOICE_AGENT_STT_PROVIDER`、`VOICE_AGENT_LLM_PROVIDER`、`VOICE_AGENT_TTS_PROVIDER` 按环节自由混搭：

| 预设值 (`VOICE_AGENT_PROVIDER`) | 流式 ASR (`STT`) | 大语言模型 (`LLM`) | 流式语音合成 (`TTS`) | 必填环境变量 |
|---|---|---|---|---|
| `dashscope`（默认） | 阿里云百炼 `paraformer-realtime-v2` | `qwen-flash` | `cosyvoice-v3-flash` (`longanyang`) | `DASHSCOPE_API_KEY` |
| `volcengine` | 火山引擎豆包流式大模型 ASR (`bigmodel`) | 火山方舟 `doubao-seed-2-0-lite-260215` | 火山豆包流式 TTS (`zh_female_xiaohe_uranus_bigtts`) | `VOLCENGINE_APP_ID`、`VOLCENGINE_ACCESS_TOKEN`、`VOLCENGINE_LLM_API_KEY` |
| `global` | Deepgram `nova-3` (`zh-CN`) | OpenAI 兼容接口 (`gpt-4o-mini` / DeepSeek 等) | Cartesia `sonic-3` (`zh`) | `DEEPGRAM_API_KEY`、`OPENAI_API_KEY`、`CARTESIA_API_KEY` |

> **混搭示例**：若希望使用百炼 Paraformer + DeepSeek (`OPENAI_BASE_URL=https://api.deepseek.com/v1`) + 百炼 CosyVoice，可保持 `VOICE_AGENT_PROVIDER=dashscope`，并设置 `VOICE_AGENT_LLM_PROVIDER=openai`、`VOICE_AGENT_LLM_MODEL=deepseek-chat` 与 `OPENAI_API_KEY`。

## 本地安装与启动

确保本机已安装 Python 3.11+ 与 `uv`（若尚未安装 `uv`，可执行 `python -m pip install --user uv`）。

### 1. 安装依赖

在仓库根目录执行：

```powershell
python -m uv sync --directory apps/voice-agent
```

### 2. 启动 Worker（连接本地 LiveKit）

先确保基础容器（LiveKit + Redis + MySQL）已通过 `make dev` 启动，并在根目录 `.env` 填入所选供应商密钥，随后运行：

```powershell
make voice-agent
```

如果在 WSL Ubuntu 22.04 中安装 GNU Make，也可在仓库根目录执行：

```powershell
wsl.exe -d Ubuntu-22.04 -- make voice-agent
```

或不依赖 `make`，直接在 PowerShell 中前台运行：

```powershell
python -m uv run --directory apps/voice-agent voice-agent dev
```

启动成功后，终端会输出 Silero VAD 预热日志并注册到 `ws://127.0.0.1:7880`。当呼叫端加入房间后，终端会依次打印：
- `[Room] 房间加入成功` 与呼叫端参与者身份
- `[Metadata] Metadata 解析结果`（正常解析或回退默认话术告警）
- `[Greeting] 主动播报开场问候语`
- `[VAD] 用户语音开始 / 用户语音结束`
- `[ASR] 识别最终文本` 与 `[EOU/ASR] 句尾端点与转写耗时`
- `[LLM] 首字耗时 (TTFT)` 与生成回复文本
- `[TTS] 首帧耗时 (TTFB)`
- `[E2E] 端到端总响应耗时 (pipeline)` 与 `(wall-clock)`
- `[Barge-in] 用户插话打断 Agent 当前播报`（发生打断时）

### 3. 本地终端免房间调试（可选）

无需启动浏览器前端时，也可直接使用内置控制台模式通过本机麦克风/扬声器单模块联调语音链路：

```powershell
python -m uv run --directory apps/voice-agent voice-agent console
```

## 单元测试

在仓库根目录执行：

```powershell
python -m uv run --directory apps/voice-agent pytest -v
```

## 插话与断句验证

默认的插话门槛是 **200 ms**，触发后 Agent 停止当前播报并取消生成。使用默认设置联调时，`VOICE_AGENT_MIN_INTERRUPTION_DURATION` 为 `0.20` 秒，`VOICE_AGENT_MIN_INTERRUPTION_WORDS` 为 `0`。

1. 从拨号台发起通话，请 Agent 生成包含多个标点的连续回复。确认第一段可在后续文本生成期间开始播报，后续段按序播放。
2. 在开场白或长回复播放期间，用耳机避免回声，插入一句连续讲话。确认当前播报停止，旧回复的剩余内容未继续播出，Agent 能根据插话开始下一轮回复。可在 Worker 终端按 `speech_id` 查看 `[Barge-in]` 日志。
3. 自动化测试检验从 VAD 阈值事件到 Worker 清空音频队列和生成退出的 **50 ms** 预算。如需记录浏览器端停止播放时间，在同一次录音中采集麦克风与远端音轨，定位有效插话和最后一帧远端语音。该测量包含 WebRTC 和浏览器播放缓冲。
