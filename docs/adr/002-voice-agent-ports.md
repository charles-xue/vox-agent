# ADR-002 语音代理采用轻量 DDD 与端口适配器

**状态与关联节点**　已采纳，M2 语音回滚与后续智能体调度。关联[模块规约](../specs/voice-agent.md)。

**决策摘要**　`voice-agent` 继续作为 LiveKit Worker 运行。领域层判断哪些原文可以写入历史，应用层协调会话与合成，适配器负责与 SDK 交互。新增语音供应商时，优先复用已有的业务规则和用例。

本文记录选择这些边界的原因。[语音代理内部架构](../architecture/voice-agent.md)维护当前组件和调用顺序，[跨端契约](../specs/contracts.md)定义房间元数据与字幕协议。本次调整仅涉及 Worker 内部。

## 一、背景（Context）

数字读法、已播范围和回滚规则原先散布在 Agent 回调、供应商事件处理和音频输出里。若在回调中继续按引擎类型分派，新增供应商时需要同时修改收发、断句和历史提交。

### 一次插话为什么会牵涉多个模块

假设模型生成 `报价3599元，预计14:30到达。`，用户在听到“报价三千五”时插话。此时模型可能已经输出整句，合成服务也可能已生成后半句的音频。下一轮模型却只能收到助手已经说完的 `报价`。若将金额的前几位写入历史，模型可能把残缺的金额当成已经告知用户的报价。

这个例子需要三类信息，任何一个组件都无法单独作出可靠判断。

| 信息 | 谁掌握证据 | 单独使用的风险 |
|---|---|---|
| 原文与朗读文本的对应关系 | 语音领域知道 `3599元` 对应“三千五百九十九元” | 按朗读字数切原文会截错位置 |
| 字词和句子的结束时间 | 合成服务返回字词事件，适配器还可从累计音频样本计算句末位置 | 事件可能迟到、修订或缺失，已经合成的音频也可能仍在队列中 |
| 播放位置与已接收的音频时长 | LiveKit 音频出口 | 播放时间本身无法说明金额或时间表达式是否完整 |

因此，架构必须同时支持**供应商事件可替换、原文确认规则可独立验证、打断时及时取消任务**。这三项需求决定了下文的职责边界。

## 二、决策内容（Decisions）

在现有语音代理进程内按对话和语音划分领域。应用层定义会话、分段合成及双向流端口，启动层选择实现。领域和应用不导入外部 SDK。通用 ASR、LLM 继续使用 LiveKit 已有接口。保留流式传递，避免在音频热路径复制帧或增加队列。

### 1. 保留 Python 的源码与测试布局

在 `apps/voice-agent/` 下，`src/` 和 `tests/` 同级，业务根包位于 `src/voice_agent/`。这延续了 [ADR-001](./001-infra-and-ddd-naming.md) 的业务命名原则。两个模块对齐业务边界和依赖方向，各自沿用构建工具的目录约定。

| 职责 | `call-control` | `voice-agent` |
|---|---|---|
| 源码根目录 | `src/main/java/` | `src/` |
| 业务根包 | `callcontrol/` | `voice_agent/` |
| 测试根目录 | `src/test/java/` | `tests/` |

在 [pyproject.toml](../../apps/voice-agent/pyproject.toml) 中，Hatchling 从 `src/voice_agent` 构建发布包，命令行入口指向 `voice_agent.main:run`，pytest 从 `tests` 发现用例。保留根包，让 `voice_agent.domain` 等导入明确标识业务归属。将各层直接放在 `src/` 下会引入 `domain`、`application` 等通用顶级包。改成 Maven 式目录则需调整打包、测试发现和路径定位，对隔离 SDK 没有额外帮助。

### 2. 让变化原因决定代码归属

轻量 DDD 将需要一起变化的规则放在同一处。以打断回滚为例，语音领域回答“这一段播到了原文哪里”，对话领域回答“本轮哪些内容可以交给下一轮模型”。两者在进程内共享原文位置与播放时间，无需为每段音频引入持久化仓储或跨进程消息。

| 位置 | 负责的决定 | 典型改动 |
|---|---|---|
| `domain/speech` | 数字识别、读法映射、对齐与单段已播前缀 | 新增一类必须完整播完才能确认的表达式 |
| `domain/conversation` | 通话话术、跨片段的历史确认范围 | 调整播放位置异常时的保守回退规则 |
| `application` | 操作顺序、异步等待、任务取消和端口定义 | 调整主叫就绪与问候的先后顺序，或处理上游中断 |
| `interfaces/livekit` | 接收外部事件，把输入交给应用 | 解析房间话术、响应 Agent 的语音节点回调 |
| `infrastructure` | 调用外部系统，转换 SDK 类型与协议 | 接入供应商字词事件、重采样、包装音频出口 |
| `bootstrap` | 读取配置、创建实例、选择并注入实现 | 按房间音色创建会话，选择分段或双向合成 |

同一个 SDK 可以出现在两侧。LiveKit 调用 `SpeechAgent.tts_node` 时，Worker 正在接收输入。用例请求 `LiveKitSession.say` 播放问候时，Worker 正在调用外部能力。按调用方向拆开后，接入回调无需了解供应商协议，供应商适配器也无需知道是谁发起了播报。

**导入边界**　`domain` 仅导入标准库和领域包，`application` 可以再导入应用包。`interfaces` 与 `infrastructure` 都可以向内依赖，彼此不直接导入。需要同时知道两侧具体实现的代码放在 `bootstrap`。

### 3. 应用定义端口，装配层选择适配器

六边形架构在这里解决“谁依赖谁”。**端口**描述用例需要的操作，**适配器**用具体 SDK 完成这些操作。下图以启动会话为例，箭头表示运行时调用或注入。

```mermaid
flowchart LR
    Worker["bootstrap.worker"] -->|调用| Start["start_session 用例"]
    Worker -->|创建并注入| Adapter["LiveKitSession 适配器"]
    Start -->|通过 Session 端口调用| Adapter
    Adapter -->|启动、等待、播报| SDK["LiveKit SDK"]
```

从源码看，[启动用例](../../apps/voice-agent/src/voice_agent/application/session/start_session.py)只导入 [Session 端口](../../apps/voice-agent/src/voice_agent/application/ports/session.py)和话术模型。它调用的实际对象由 [Worker](../../apps/voice-agent/src/voice_agent/bootstrap/worker.py) 提供。端口使用 Python `Protocol`，实现只需提供约定的方法和签名，无需显式继承。测试可以注入记录调用顺序的内存对象。

语音合成保留[两种端口](../../apps/voice-agent/src/voice_agent/application/ports/synthesis.py)，因为两条路径的资源生命周期不同。

| 端口 | 一次播报如何执行 | 选择依据 |
|---|---|---|
| `SegmentSynthesizer` | 应用逐段提交文本，读完并关闭当前段后再开始下一段 | 引擎可以针对完整文本段返回音频 |
| `DuplexStream` | 一次播报共用一条流，在继续输入文本的同时读取音频，正常结束时关闭一次输入 | 引擎能在同一任务中持续接收文本并输出音频 |

仅支持流式返回音频，不能据此推断引擎也支持持续追加文本。将两者统一成一次性 `synthesize(text) -> bytes` 会迫使双向路径等待整段输入，同时失去显式结束输入的时机。当前由[合成装配代码](../../apps/voice-agent/src/voice_agent/bootstrap/synthesis.py)识别 CosyVoice，其他引擎走分段路径。ASR 与 LLM 的现有接口已能满足装配需要，因此沿用 SDK 抽象。

### 4. 分开处理生成取消和已播内容确认

取消决定**从现在起停止哪些工作**，回滚决定**此前哪些内容已经播出**。两个动作发生在同一次打断中，依据不同。

1. **停止生成。** [合成用例](../../apps/voice-agent/src/voice_agent/application/speech/synthesis.py)负责回收发送任务和未完成的读取。正常结束时提交剩余文本，取消时丢弃未提交的数字候选。适配器负责释放本次连接和流，避免上一轮消息进入下一轮。
2. **保留播放证据。** 每轮独立维护原文映射和时间轴。音频帧携带片段引用，后到的时间戳可修订同一片段。首帧前重试复用原文映射并重建时间轴，避免重复登记文字。
3. **只提交一次。** [音频出口](../../apps/voice-agent/src/voice_agent/infrastructure/livekit/audio_output.py)在播放完成回调中调用 [confirmed_history](../../apps/voice-agent/src/voice_agent/domain/conversation/rollback.py)。它以已接收的音频时长限制播放位置，逐段求出安全原文前缀。出口将结果交给 LiveKit 的原有历史提交流程，应用层不再另写一份助手消息。

回到开头的例子，即使合成服务已经返回整句，金额中途打断仍只确认 `报价`。有可信时间戳证明“元”已播完时，才可保留 `报价3599元`。时间戳不足时允许少保留一部分，以降低模型误以为用户已经听到关键信息的风险。更多边界见[流式数字识别与回滚](../specs/voice-agent.md#流式数字识别与回滚)。

## 三、影响与后果（Consequences）

核心规则和任务取消可用内存替身测试。供应商适配器承担时间单位、缺失值与事件顺序的转换，需维护额外的边界测试。LiveKit 仍负责实际播放和唯一一次历史提交，浏览器端听感与停播偏差仍需真人复验。

### 变更范围与验证方式

| 需求 | 优先修改的位置 | 重点验证 |
|---|---|---|
| 调整金额读法 | `domain/speech` 的识别、读法和映射 | [领域测试](../../apps/voice-agent/tests/domain/)检查跨块输入和原文映射，[双向合成测试](../../apps/voice-agent/tests/integration/test_cosyvoice.py)检查金额中途打断和后文恢复确认 |
| 调整开场白触发条件 | `application/session` | [启动顺序测试](../../apps/voice-agent/tests/application/test_start_session.py)覆盖真实通话、控制台与空问候 |
| 新增双向 TTS | 在 `infrastructure/tts` 适配事件与流，在 `bootstrap` 注册引擎并选择路径 | 用[合成用例测试](../../apps/voice-agent/tests/application/test_synthesis.py)验证取消和错误传播，参照[供应商集成测试](../../apps/voice-agent/tests/integration/test_cosyvoice.py)检查重试、迟到事件和下一轮历史 |
| 引入后续智能体调度 | 由应用层协调任务，独立的路由规则归入领域，外部调用按需定义端口 | 验证打断后旧任务结果不会进入新一轮，语音回调无需维护调度状态 |

分层增加了定位一次播报时需要阅读的文件数，也要求开发者维护端口语义和适配器测试。[依赖检查](../../apps/voice-agent/tests/architecture/test_dependencies.py)随 pytest 运行，检查静态导入方向和循环依赖。它无法证明异步取消及时或音频与历史吻合，这些行为由[合成与插话集成测试](../../apps/voice-agent/tests/integration/test_speech_agent.py)和[浏览器固定话术复验](../../apps/voice-agent/README.md#固定话术复验)分别验证。

### 何时重新评估

如果新引擎无法用现有两种端口表达其输入与取消语义，或未来需要把历史提交权从 LiveKit 移交给独立会话服务，应重新评估端口和状态归属。涉及分层原则或历史提交责任的变更，按[文档规范](../doc-guidelines.md)追加新的架构决策记录。
