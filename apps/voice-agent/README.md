# 实时语音对话代理（voice-agent）

基于 Python 3.11+ 与 `livekit-agents` 构建的全双工实时语音 Worker。自动监听并加入 LiveKit 新房间，解析 Room Metadata 中的外呼话术配置（`systemPrompt` 与 `greeting`），串联 **本地 Silero VAD + 流式 ASR + 流式 LLM + 流式 TTS** 管道，支持用户中途插话打断（Barge-in）、实时双向字幕（`lk.transcription`）同步以及全链路延迟可观测日志输出。

## 模块结构

从 [main.py](src/voice_agent/main.py) 启动，进入 [bootstrap](src/voice_agent/bootstrap/) 装配 Worker。按改动类型查找代码：

| 要改的行为 | 入口 |
|---|---|
| 房间事件与话术解析 | [interfaces/livekit](src/voice_agent/interfaces/livekit/) |
| 开场顺序、异步合成与取消 | [application](src/voice_agent/application/) |
| 数字读法、对齐与回滚 | [domain](src/voice_agent/domain/) |
| 合成协议、音频输出与遥测 | [infrastructure](src/voice_agent/infrastructure/) |

开发前先核对[跨端契约](../../docs/specs/contracts.md)和[语音规约](../../docs/specs/voice-agent.md)。[架构说明](../../docs/architecture/voice-agent.md)解释端口的调用方向和资源释放顺序，[ADR-002](../../docs/adr/002-voice-agent-ports.md)记录分层与目录选型的原因。

## 多供应商配置

配置优先级从高到低为当前进程环境变量、模块目录 `.env`、仓库根目录 `.env`。未设置 `LIVEKIT_URL` 时，Worker 使用 `LIVEKIT_WS_URL`，默认连接 `ws://127.0.0.1:7880`。

通过 `VOICE_AGENT_PROVIDER` 一键切换整套供应商预设，也可通过 `VOICE_AGENT_STT_PROVIDER`、`VOICE_AGENT_LLM_PROVIDER`、`VOICE_AGENT_TTS_PROVIDER` 按环节自由混搭：

| 预设值 (`VOICE_AGENT_PROVIDER`) | 流式 ASR (`STT`) | 大语言模型 (`LLM`) | 流式语音合成 (`TTS`) | 必填环境变量 |
|---|---|---|---|---|
| `dashscope`（默认） | 阿里云百炼 `paraformer-realtime-v2` | `qwen-flash` | `cosyvoice-v3-flash` (`longanyang`) | `DASHSCOPE_API_KEY` |
| `volcengine` | 火山引擎豆包流式大模型 ASR (`bigmodel`) | 火山方舟 `doubao-seed-2-0-lite-260215` | 火山豆包流式 TTS (`zh_female_xiaohe_uranus_bigtts`) | `VOLCENGINE_APP_ID`、`VOLCENGINE_ACCESS_TOKEN`、`VOLCENGINE_LLM_API_KEY` |
| `global` | Deepgram `nova-3` (`zh-CN`) | OpenAI 兼容接口 (`gpt-4o-mini` / DeepSeek 等) | Cartesia `sonic-3` (`zh`) | `DEEPGRAM_API_KEY`、`OPENAI_API_KEY`、`CARTESIA_API_KEY` |

> **混搭示例**：若希望使用百炼 Paraformer + DeepSeek (`OPENAI_BASE_URL=https://api.deepseek.com/v1`) + 百炼 CosyVoice，可保持 `VOICE_AGENT_PROVIDER=dashscope`，并设置 `VOICE_AGENT_LLM_PROVIDER=openai`、`VOICE_AGENT_LLM_MODEL=deepseek-chat` 与 `OPENAI_API_KEY`。

## 双向流式合成与字级回滚

默认的 `dashscope` 预设使用 `cosyvoice-v3-flash` 和 `longanyang`，沿用 `DASHSCOPE_API_KEY`。每次播报只开启一个 WebSocket 合成任务，发送文本的同时接收 PCM 音频。普通文本块无需等待句末即可发送，同一块中的多个短句按标点分开发送。遇到 Markdown 标记时，过滤器会缓冲待解析的内容。其他供应商沿用按标点逐段合成的方式。

双向合成会暂存块尾尚未完整的数字。例如连续收到 `报价3`、`59`、`9元` 时，先发送“报价”，再一次发送“三千五百九十九元”。完整播出后，历史保留 `报价3599元`。支持金额、时间、日期、电话、订单号、百分比和楼栋的[中文读法](../../docs/specs/voice-agent.md#输入边界与读法)。实际音色与停顿需用通话确认。

类型不明确或达到[等待上限](../../docs/specs/voice-agent.md#等待与打断)时按原文发送。等待超限时，日志 `[TTS] numeric fallback` 记录触发原因和等待时长。插话时丢弃未发送的数字。

Worker 自动请求字级时间戳。更换音色前可查看[百炼音色支持列表](https://help.aliyun.com/zh/model-studio/cosyvoice-voice-list)。若服务在出音前明确拒绝时间戳，Worker 会在 LiveKit 的重试预算内关闭该选项重试。未返回字词时间戳时，按服务端已确认的整句音频时长回滚。

打断时只保留播放位置之前能连续匹配原文的字词。例如 `199元` 被读成“一百九十九元”时，若对应关系无法确认，当前句只保留金额之前已对齐的部分。整句播完后按原文记入历史，下一句重新对齐。播放位置取自 Worker 的 LiveKit 音频出口，浏览器缓冲仍会影响用户实际听到的位置。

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

默认配置下，Worker 会注册到 `ws://127.0.0.1:7880`。可通过以下日志排查入房、播报与打断问题。异步事件的打印顺序可能交错。

- `[Room] 房间加入成功` 与呼叫端参与者身份
- `[Metadata] Metadata 解析结果` 是 INFO 日志，`used_fallback` 表示是否回退了话术字段。排查异常时也要查看解析器的 `Room metadata` 警告。仅忽略非法音色时，话术可能仍然有效。
- `[Greeting] 主动播报开场问候语`
- `[VAD] 用户语音开始 / 用户语音结束`
- `[ASR] 识别最终文本` 与 `[EOU/ASR] 句尾端点与转写耗时`
- `[LLM] 首字耗时 (TTFT)` 与生成回复文本
- `[TTS] 首帧耗时 (TTFB)`
- `[TTS] CosyVoice` 的 `sentence` 为服务端句子编号，`aligned_words` 为该句能连续匹配的字词数，`end_ms` 为句末在本次合成音频中的位置。该日志在句子合成结束时输出，实际播放进度见 `[Playback]`。
- `[E2E] 端到端总响应耗时 (pipeline)` 与 `(wall-clock)`
- `[Barge-in] 用户插话打断 Agent 当前播报`（发生打断时）
- `[Playback]` 的 `played_ms` 是音频出口报告的播放位置，`captured_ms` 是出口已接收的音频时长，`cutoff_ms` 是取两者较小值后的截断位置。`played_chars` 为保留的原文总字数，其中的标点数量另记为 `punctuation_chars`。这些时长不含浏览器扬声器侧的实测信息。

### 3. 本地终端免房间调试（可选）

无需启动浏览器前端时，也可直接使用内置控制台模式通过本机麦克风/扬声器单模块联调语音链路：

```powershell
python -m uv run --directory apps/voice-agent voice-agent console
```

## 自动化测试

在仓库根目录执行。测试目录 [tests/](tests/) 与 [src/](src/) 同级。第一条命令快速检查分层、领域和应用，第二条覆盖全部测试，包括 LiveKit 集成用例。

```powershell
python -m uv run --directory apps/voice-agent pytest -q tests/architecture tests/domain tests/application
python -m uv run --directory apps/voice-agent pytest -v
```

已安装依赖的 Windows 环境也可在仓库根目录执行 `.\apps\voice-agent\.venv\Scripts\python.exe -m pytest apps/voice-agent/tests -v`。自动化检查的范围见[验证基线](../../docs/specs/voice-agent.md#四测试与验证基线)。

## 插话、断句与上下文回滚验证

默认的插话门槛是 **200 ms**，触发后 Agent 停止当前播报并取消生成。使用默认设置联调时，`VOICE_AGENT_MIN_INTERRUPTION_DURATION` 为 `0.20` 秒，`VOICE_AGENT_MIN_INTERRUPTION_WORDS` 为 `0`。

1. 从拨号台发起通话，请 Agent 生成包含多个标点的连续回复。确认第一段可在后续文本生成期间开始播报，后续段按序播放。使用默认百炼链路时，查看 `[TTS] CosyVoice` 的 `aligned_words`，普通中文话术应能对齐字词。服务端可能将多个短句合并。
2. 在开场白或长回复播放期间，用耳机避免回声，插入一句连续讲话。确认当前播报停止，旧回复的剩余内容未继续播出，Agent 能根据插话开始下一轮回复。可在 Worker 终端按 `speech_id` 查看 `[Barge-in]` 日志。
3. 自动化测试检验从 VAD 阈值事件到 Worker 清空音频队列和生成退出的 **50 ms** 预算。如需记录浏览器端停止播放时间，在同一次录音中采集麦克风与远端音轨，定位有效插话和最后一帧远端语音。该测量包含 WebRTC 和浏览器播放缓冲。
4. 让 Agent 自选几个容易区分的信息并按顺序念出，在句中打断并问它刚才说了什么。核对 `[Playback]` 的播放位置及 `[LLM]` 的 `interrupted=True` 上下文文本。再用含有金额的话术试一次，确认没有把未播完的价格写入历史。遇到没有词结束时间戳的供应商，回滚保留已完整播出的分段。

### 固定话术复验

使用相同的音色和语速，把下表话术逐条填入拨号台的开场白。打断用例在目标位置插话“停一下，请只重复刚才实际说完的内容”。以扬声器停止时的最后一个词为准，分别记录已听内容、`[Playback]` 截断位置、会话历史和下一轮复述。标点差异单列。下表假设有可信的词结束时间。

| 观察项 | 复验用开场白示例 | 应检查的历史 |
|---|---|---|
| T01 正常播放 | `今天下午上门，请保持电话畅通。` | 等待完整播完再提问，历史保留整句 |
| T02 标点和多记 | `请依次确认姓名，电话，地址和预约时间。` | 若最后听完“姓名”，历史应到“姓名”，不带逗号和“电话” |
| T03 地址之后的内容 | `花园3栋，维修空调，预约时间为明天上午九点，请您确认。` | 若最后听完“预约时间”，历史应到“预约时间”，原文仍为 `3栋`，不含“明天” |
| T04 未播信息隔离 | `请先确认地址，取件地点是东门服务台。` | 若只听完“地址”，历史中不应出现取件地点 |
| T05 金额和时间 | `报价3599元，预计14:30到达，请您留意电话。` | 应听到“三千五百九十九元”。分别在金额中途、金额刚读完、时间中途打断，对照[原文截断样例](../../docs/specs/voice-agent.md#流式数字识别与回滚) |
| T06 连续打断 | `我会依次介绍维修安排、收费标准和后续服务。` | 在开场白与下一轮回复中各打断一次。逐轮检查已播前缀，第一轮被取消的尾部不得补入第二轮 |

若历史与实际听到的内容一致，但模型复述不同，记录复述差异。若历史提前或滞后，保留该轮的播放位置、字词对齐数量和最后听到的词，区分时间戳缺失与客户端播放缓冲。下一轮实际输入可在[会话集成测试](tests/integration/test_speech_agent.py)中核对。真人复验结果记录在[进度看板](../../docs/milestones.md)。
