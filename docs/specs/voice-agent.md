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
│   ├── pipeline_factory.py  # 按环境变量与房间 voice 组装 VAD + 多供应商 ASR/LLM/TTS
│   └── telemetry.py         # 订阅管道事件并输出结构化阶段耗时日志
└── tests/
    ├── test_metadata_parser.py
    └── test_pipeline_and_telemetry.py
```

---

## 三、核心行为不变量

1. **自动入房与 Metadata 容错解析**
   - 入房后读取 `ctx.room.metadata`，按 [`contracts.md`](./contracts.md) 第二节提取 `systemPrompt`、`greeting` 与可选 `voice`。
   - 当 `metadata` 为空、损坏 JSON 或字段非法时，输出 `[Metadata]` `WARN` 日志并回退内置默认话术与环境变量默认音色，保障单模块 `console` 模式或独立联调不断连。
2. **开场问候主动播报**
   - 等待主叫参与者就绪且 `greeting` 非空时，主动调用 `session.say(greeting, allow_interruptions=True)` 播报首句问候。
3. **全双工打断（Barge-in）与实时字幕同步**
   - 全程开启语音打断支持：用户在 Agent 播报中途开口说话时，立即截断当前 TTS 输出并转入新一轮识别与回复。
   - 开启会话级 `lk.transcription` 转发，实时向房间推送用户流式识别字幕与 Agent 播报字幕。
4. **多供应商可插拔组装**
   - 支持通过 `VOICE_AGENT_PROVIDER` 一键切换预设（默认 `dashscope` 阿里云百炼，可选 `volcengine` 火山引擎、`global` Deepgram+OpenAI+Cartesia），也支持通过 `VOICE_AGENT_STT_PROVIDER` / `VOICE_AGENT_LLM_PROVIDER` / `VOICE_AGENT_TTS_PROVIDER` 跨供应商混搭。
   - 若 Room Metadata 中传入非空 `voice`，优先覆盖当前会话的 TTS 音色。
5. **全链路延迟可观测日志**
   - 终端必须清晰打印结构化事件标签：`[Room]`、`[Metadata]`、`[Greeting]`、`[VAD]`、`[ASR]` / `[EOU/ASR]`、`[LLM]`（含 TTFT）、`[TTS]`（含 TTFB）、`[E2E]`（端到端响应耗时）与 `[Barge-in]`。

---

## 四、测试与验证基线

- 在仓库根目录执行 `python -m uv run --directory apps/voice-agent pytest -v`，覆盖 Metadata 正常/空值/异常 JSON 解析、多供应商管道组装与遥测指标计算。
