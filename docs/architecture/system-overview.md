# VoxAgent 系统架构概览

> **文档性质**：空间维度现态活文档（Living Architecture），随里程碑演进就地更新，反映系统当前的限界上下文拓扑、跨端交互时序与性能预算。

---

## 一、DDD 限界上下文与模块拓扑

VoxAgent 按领域驱动设计（DDD）将业务职责划分为三个应用模块与一层基础运行底座：

| 模块路径 | 业务限界上下文 | 核心职责 | 当前技术栈 |
|---|---|---|---|
| `apps/dialer-console` | 拨号与字幕控制台 | 发起模拟外呼、采集麦克风音频、静音/挂断控制、渲染双向流式字幕 | TypeScript + Vite + React + Mantine + `livekit-client` |
| `apps/call-control` | 通话控制服务 | 管理外呼会话与话术规则、创建 LiveKit 房间并写入 Metadata、签发客户端鉴权 Token、持久化通话记录 | Java 17 + Spring Boot 3.3 + MyBatis-Plus + Flyway + `livekit-server` SDK |
| `apps/voice-agent` | 实时语音对话代理 | 监听房间任务自动入房、解析话术配置、执行 `VAD → 流式 ASR → LLM → 流式 TTS` 全双工管道与打断处理 | Python 3.11+ + `livekit-agents` + Silero VAD + 多供应商流式语音/LLM 插件 |
| `infra/` & `compose.yaml` | 本地实时与存储底座 | 提供 WebRTC SFU 媒体路由、房间状态协调与业务数据持久化 | LiveKit Server `v1.13` + Redis `7.4` + MySQL `8.4` |

### 上下文映射与依赖关系（Context Map）

```mermaid
flowchart LR
    Console["apps/dialer-console<br/>(拨号与字幕控制台)"]
    Control["apps/call-control<br/>(通话控制服务)"]
    Agent["apps/voice-agent<br/>(实时语音对话代理)"]
    LK[("LiveKit Server<br/>+ Redis")]
    DB[("MySQL 8.4")]

    Console -- "HTTP REST<br/>(specs/contracts.md)" --> Control
    Control -- "CreateRoom + Room Metadata<br/>(specs/contracts.md)" --> LK
    Control -- "Flyway + MyBatis-Plus" --> DB
    Console <-- "WebRTC 双向音频 + lk.transcription" --> LK
    LK <-- "Agent Worker Job + 音频流/字幕流" --> Agent
```

---

## 二、端到端通话交互时序

```mermaid
sequenceDiagram
    autonumber
    actor User as 测试用户
    participant Console as dialer-console<br/>(浏览器端)
    participant Control as call-control<br/>(通话控制服务)
    participant LK as LiveKit Server<br/>(+ Redis)
    participant DB as MySQL
    participant Agent as voice-agent<br/>(实时语音代理)

    User->>Console: 点击“模拟外呼”（可选自定义话术/音色）
    Console->>Control: POST /api/calls/start
    Control->>Control: 构建 CallSession & CallScript（校验与默认值回退）
    Control->>LK: CreateRoom(roomName, metadata=话术JSON) + 签发 caller JWT
    Control->>DB: INSERT INTO call_record
    Control-->>Console: 200 OK {roomName, token, livekitUrl}

    Console->>LK: 连接 WebRTC 房间并发布麦克风音轨
    LK->>Agent: 派发房间 Job 通知 Agent Worker
    Agent->>LK: 自动入房，读取 Room Metadata 话术与音色配置
    Agent->>Agent: 启动会话并等待主叫就绪
    Agent-->>LK: 播报开场问候语（TTS 音频帧 + lk.transcription 字幕）
    LK-->>Console: 播放 Agent 语音 & 渲染 Agent 流式字幕

    loop 全双工对话与随时打断 (Barge-in)
        User->>Console: 说话（或中途插话打断）
        Console->>LK: 上行 WebRTC 音频流
        LK->>Agent: 订阅用户音轨
        Agent->>Agent: Silero VAD 检测语音并行送 ASR 转写
        opt 用户语音跨过插话门槛且当前播报可打断
            Agent->>Agent: 取消本轮生成并清空待播音频
            Agent->>Agent: 按播放位置确认原文前缀，由 LiveKit 会话提交历史
        end
        Agent-->>LK: 推送用户侧实时识别字幕 (中间态/最终态)
        LK-->>Console: 按 segment.id 原地刷新用户字幕
        Agent->>Agent: 流式提交 LLM 回复，默认 CosyVoice 并发接收音频和字词时间戳
        Agent-->>LK: 下行回复音轨 + Agent 实时字幕
        LK-->>Console: 播放回复语音 & 刷新 Agent 字幕
    end

    User->>Console: 点击“挂断”
    Console->>LK: 释放本地麦克风并 Disconnect 离开房间
    LK->>Agent: 感知主叫离开，清理语音管道并退出房间
```

---

## 三、端到端低延迟预算（Voice-to-Voice $\le 1000\text{ms}$ 基线）

从用户说完一句话（句尾静音触发）到听到 Agent 回复首音（TTFA）的链路耗时预算如下：

| 链路阶段 | 目标耗时预算 | 关键架构手段 |
|---|---|---|
| **WebRTC 双向媒体传输** | `~30 - 60 ms` | 本地 UDP `7882` 直连 LiveKit SFU，Opus 低延迟音频帧 |
| **VAD 句尾端点判定（EOU）** | `~200 - 250 ms` | 本地 CPU 运行 Silero VAD，调优静音端点检测阈值 |
| **流式 ASR 最终确认** | `~100 - 150 ms` | 边说边转写的 WebSocket 流式 ASR，句尾仅需增量收敛 |
| **LLM 首 Token 延迟（TTFT）** | `~250 - 350 ms` | 低延迟流式模型（如 `qwen-flash` / `doubao-lite` / `gpt-4o-mini`），按短句流式送入 TTS |
| **流式 TTS 首包音频合成** | `~150 - 200 ms` | WebSocket 流式 TTS，首包即刻推流无需等待整句生成完毕 |
| **合计端到端响应延迟** | **`~730 - 1010 ms`** | 由 [会话遥测](../../apps/voice-agent/src/voice_agent/infrastructure/observability/telemetry.py) 在终端输出分阶段实测指标 |

打断预算从 Silero VAD 首次报告语音跨过插话门槛起算，至 Agent 停止下行输出并取消 LLM 和 TTS，目标为 **50 ms**。LiveKit 直接取消当前 `SpeechHandle` 并清理音频队列。客户端已接收的音频仍受 WebRTC 播放缓冲影响。

Worker 的 `[E2E]` 日志提供两个观测值。`pipeline` 汇总句尾端点、模型首字和合成首帧耗时，`wall-clock` 记录从检测到用户停止说话到 Agent 开始播报的间隔。两者均未测量浏览器扬声器出声时间。端到端听感和停播偏差需在[浏览器联调](../../apps/voice-agent/README.md#插话断句与上下文回滚验证)中核对。

---

## 四、双向合成的数字读法与原文回滚设计

默认 CosyVoice 路径在 Worker 内将原文转换为朗读文本，其他引擎按标点分段。用户插话时，下一轮模型只接收音频出口可确认的原文前缀。控制服务和拨号台继续使用既有[房间与字幕契约](../specs/contracts.md)。

具体读法和确认条件见[语音模块规约](../specs/voice-agent.md#流式数字识别与回滚)。收发任务、时间戳修订和原文映射见[语音代理架构](./voice-agent.md#双向合成的数字读法与原文回滚设计)。
