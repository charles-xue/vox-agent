# 实时语音对话代理模块规约（`voice-agent`）

- **模块路径**：[`../../apps/voice-agent/`](../../apps/voice-agent/)
- **对外契约（SSOT）**：[`./contracts.md`](./contracts.md)（第二节 Room Metadata 契约 & 第三节 实时双向字幕契约）
- **延迟预算基线**：[`../architecture/system-overview.md`](../architecture/system-overview.md)（第三节 Voice-to-Voice $\le 1000\text{ms}$）

---

## 一、限界上下文职责

`voice-agent` 是外呼系统的**实时语音 AI 执行面**，作为 LiveKit Agent Worker 运行，负责自动接入新外呼房间，解析话术与音色配置，驱动 **Silero VAD + 流式 ASR + 流式 LLM + 流式 TTS** 全双工对话管道，处理用户随时插话打断（Barge-in），同步双向实时字幕并输出分阶段延迟遥测日志。

---

## 二、模块内部结构

```text
apps/voice-agent/
├── pyproject.toml
├── uv.lock
├── src/voice_agent/
│   ├── main.py              # Worker 启动入口、加载根 .env 并注册到 LiveKit
│   ├── entrypoint.py        # 房间连接、主叫就绪等待、会话启动与开场白播报
│   ├── metadata_parser.py   # 解析校验 Room Metadata JSON，提供缺省与异常回退
│   ├── pipeline_factory.py  # 组装 VAD、插话策略及多供应商语音管道
│   ├── speech_agent.py      # 流式标点断句与逐段合成
│   └── telemetry.py         # 订阅管道事件并输出结构化阶段耗时日志
└── tests/
    ├── test_metadata_parser.py
    ├── test_pipeline_and_telemetry.py
    └── test_speech_agent.py
```

---

## 三、核心行为不变量

1. **自动入房与 Metadata 容错解析**
   - 入房后读取 `ctx.room.metadata`，按 [`contracts.md`](./contracts.md) 第二节提取 `systemPrompt`、`greeting` 与可选 `voice`。
   - 当 `metadata` 为空、损坏 JSON 或字段非法时，输出 `[Metadata]` `WARN` 日志并回退内置默认话术与环境变量默认音色，保障单模块 `console` 模式或独立联调不断连。
2. **开场问候主动播报**
   - 等待主叫参与者就绪且 `greeting` 非空时，主动调用 `session.say(greeting, allow_interruptions=True)` 播报首句问候。
3. **全双工打断（Barge-in）**
   - 开场白和模型回复均可打断。默认使用 Silero VAD 判定插话，语音累计跨过 **200 ms** 即触发取消，无需等待 ASR 出字或句尾判定。低于门槛的瞬时语音活动不会触发这条快速打断路径。
   - 从 VAD 检出有效插话起，Agent 应在 **50 ms** 内停止当前音频输出、清除待播放帧并取消本轮 LLM 和 TTS 生成。会话继续接收用户音频和 ASR 转写，供下一轮回复使用。
   - 已有的 `VOICE_AGENT_MIN_INTERRUPTION_DURATION`（秒，默认 `0.20`）和 `VOICE_AGENT_MIN_INTERRUPTION_WORDS`（默认 `0`）可用于现场调优。非零字数门槛会引入 ASR 等待，延迟验收使用默认值。
4. **流式标点断句与实时字幕**
   - TTS 按中文和英文逗号、句号、问号、感叹号、分号及顿号接收文本。断句跨 LLM 数据块累积，遇到边界就按顺序提交并刷新 TTS 输入，保留有内容的段落的标点。数字之间的半角逗号和句点保留在同一段。
   - LLM 流正常结束时提交剩余文本，跳过纯空白或纯分隔符片段。打断时丢弃未提交文本及尚未播放的音频，下一轮重新累积文本。
   - 双向字幕继续遵循 [`contracts.md`](./contracts.md) 第三节。
5. **多供应商可插拔组装**
   - 支持通过 `VOICE_AGENT_PROVIDER` 一键切换预设（默认 `dashscope` 阿里云百炼，可选 `volcengine` 火山引擎、`global` Deepgram+OpenAI+Cartesia），也支持通过 `VOICE_AGENT_STT_PROVIDER` / `VOICE_AGENT_LLM_PROVIDER` / `VOICE_AGENT_TTS_PROVIDER` 跨供应商混搭。
   - 若 Room Metadata 中传入非空 `voice`，优先覆盖当前会话的 TTS 音色。
6. **全链路延迟可观测日志**
   - 终端必须清晰打印结构化事件标签：`[Room]`、`[Metadata]`、`[Greeting]`、`[VAD]`、`[ASR]` / `[EOU/ASR]`、`[LLM]`（含 TTFT）、`[TTS]`（含 TTFB）、`[E2E]`（端到端响应耗时）与 `[Barge-in]`。

---

## 四、测试与验证基线

- 在仓库根目录执行 `python -m uv run --directory apps/voice-agent pytest -v`，覆盖 Metadata 容错、多供应商组装、遥测、断句顺序与打断后的流取消。进程内时延测试从 VAD 阈值事件开始计时，检查音频清缓冲及生成退出。
- 浏览器实测从有效插话到下行最后一个 Agent 音频帧，覆盖 WebRTC 传输与客户端播放缓冲。联调步骤见 [voice-agent 使用指南](../../apps/voice-agent/README.md)。
