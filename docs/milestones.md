# VoxAgent 里程碑与节点进度跟踪

> **说明**：本文件是项目时间维度（里程碑目标、Issue 拆解与验收状态）的**唯一进度看板**。各模块当前的完整业务规则、接口真值与架构设计请查阅 [`specs/`](./specs/) 与 [`architecture/`](./architecture/)。

---

## Milestone 1: v0.1 - L1 全双工基础通话（已完成）

**里程碑目标**：拉通 `dialer-console`（浏览器） ↔ `LiveKit` ↔ `voice-agent`（实时语音管道） ↔ `call-control`（通话控制与 Token 服务），实现 **1 秒内**基础全双工语音对话与实时双向字幕。

### 开发节点（Issues）

#### ✅ Issue #1 `[infra]` 初始化 Monorepo 目录结构与 Docker Compose 基础环境
- **模块标签**：`mod:infra` | **优先级**：`P0-blocker` | **开发分支**：`infra-dev` | **状态**：已完成
- **关联文档**：[`specs/infra.md`](./specs/infra.md)、[`adr/001-infra-and-ddd-naming.md`](./adr/001-infra-and-ddd-naming.md)
- **验收标准**：确立 DDD 业务命名目录结构；一条 `make dev` 命令幂等拉起 LiveKit Server、Redis、MySQL 并全部通过健康检查。

#### ✅ Issue #2 `[call-control]` 搭建 Spring Boot 控制面并实现房间创建与 Token 签发接口
- **模块标签**：`mod:call-control` | **优先级**：`P0-blocker` | **开发分支**：`call-control-dev` | **状态**：已完成
- **关联文档**：[`specs/call-control.md`](./specs/call-control.md)、[`specs/contracts.md`](./specs/contracts.md)、[`architecture/call-control.md`](./architecture/call-control.md)
- **验收标准**：基于 DDD 四层实现 `POST /api/calls/start`，完成话术校验与默认值回退，创建 LiveKit 房间写入 Metadata，签发前端鉴权 JWT 并持久化 `call_record`。

#### ✅ Issue #3 `[voice-agent]` 接入 LiveKit Agents 跑通 VAD + 流式 ASR + LLM + 流式 TTS 链路
- **模块标签**：`mod:voice-agent` | **优先级**：`P0-blocker` | **开发分支**：`voice-agent-dev` | **状态**：已完成
- **关联文档**：[`specs/voice-agent.md`](./specs/voice-agent.md)、[`specs/contracts.md`](./specs/contracts.md)
- **验收标准**：Agent 自动入房解析 Room Metadata（含 `greeting`、`systemPrompt` 与可选 `voice`）并主动播报开场问候；支持全双工流式回复、随时插话打断（Barge-in）、`lk.transcription` 字幕同步及终端分阶段延迟日志输出。

#### ✅ Issue #4 `[dialer-console]` 开发网页模拟拨号台与实时双向字幕面板
- **模块标签**：`mod:dialer-console` | **优先级**：`P0-blocker` | **开发分支**：`dialer-console-dev` | **状态**：已完成
- **关联文档**：[`specs/dialer-console.md`](./specs/dialer-console.md)、[`specs/contracts.md`](./specs/contracts.md)
- **验收标准**：点击“模拟外呼”连接麦克风并入房，支持可选话术/音色配置、静音切换、挂断彻底释放麦克风、自动播放恢复提示及双向流式字幕原地刷新；支持根目录 `.\start.ps1` / `make all` 四端一键联调。

---

> M2–M4 的 Issue 编号和优先级取自 GitHub，状态记录本仓库的开发与验收进度。标为「计划」的开发分支为拟用名称。

## Milestone 2: v0.2 - L2 打断回滚与星型多智能体底座（待完成）

**里程碑目标** 实现低延迟语音打断和对话上下文回滚，搭建 `1 主 + N 子` 星型调度，并在子智能体或工具调用耗时时保持通话流畅。[GitHub 里程碑 2](https://github.com/charles-xue/vox-agent/milestone/2)

### 开发节点（Issues）

#### ✅ Issue #7 `[voice-agent]` 实现毫秒级插话打断与流式标点断句

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `barge-in-dev` | **状态** 已通过本地验收 | **附加标签** `perf`
- **关联文档** [`specs/voice-agent.md`](./specs/voice-agent.md)、[`architecture/system-overview.md`](./architecture/system-overview.md)
- **验收标准** 检测到超过 **200 ms** 的有效插话后，在 **50 ms** 内停止播报并取消当前生成协程。LLM 输出按逗号、句号断句后逐段送入 TTS。[GitHub Issue #7](https://github.com/charles-xue/vox-agent/issues/7)
- **验证结果** 2026-12-22 在 `9c65dda` 上通过 29 项自动化测试和浏览器真人通话验收。此前本地 LiveKit 房间使用模拟 VAD 事件和合成音轨联调 4 次，Worker 停播并取消生成均在 **4 ms** 内，RTC 订阅端最后一帧在阈值事件后 **66–87 ms** 收到。真人验收未单独测量浏览器端到端时延。

#### ⬜ Issue #8 `[voice-agent]` 实现打断后的上下文回滚

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `context-rollback-dev` | **状态** 开放（T02 已完成三轮真人复验，关键业务信息与复述异常待核验）
- **关联文档** [语音规约](./specs/voice-agent.md)、[双向合成与回滚设计](./architecture/voice-agent.md#双向合成的数字读法与原文回滚设计)、[跨端契约](./specs/contracts.md)
- **验收标准** 跟踪 TTS 实际播放的字数和时长。打断后，对话历史只保留用户已听到的内容，下一轮以实际播出的部分作为上下文。[GitHub Issue #8](https://github.com/charles-xue/vox-agent/issues/8)
- **双向合成验收** 默认 CosyVoice 在同一任务内边发文本边收音频，句中打断时按可信字词结束时间保留已播前缀。缺少字词时间时仅保留已播完的句子。
- **自动化基线** `cad2771` 的 49 项测试通过，覆盖双向收发、标点断句、时间戳修订、金额截断保护、缺失降级、重采样、开场白和连续打断等场景。内存音频出口模拟播放到“您”时，下一轮 LLM 输入只保留“您”。此前本地 LiveKit 房间使用合成音频和模拟 VAD 事件联调，打断后会话历史和下一轮 LLM 输入均只包含第一段已播文本。
- **2026-12-22 真人验收** T01 正常播放、T04 未播信息隔离、T06 连续打断通过。T02 复述多约两个字符（含标点），尚未确认偏差发生在历史写入还是模型复述。T03 已听到预约时间，复述仅到居住地址。T05 金额逐位朗读，金额中途打断的保护效果尚待验证。
- **数字识别与暂存** 首阶段 74 项自动化测试通过。双向合成模拟验证了普通前缀先发、跨块金额和时间完整提交、超时透传及插话丢弃缓存。
- **中文读法转换** 第二阶段 104 项自动化测试通过。模拟 WebSocket 已验证发送中文读法，LiveKit 会话搭配内存音频出口验证了开场白四处打断后历史与下一轮模型输入保留原文。
- **2026-12-23 回滚验证** 第三阶段 134 项自动化测试通过。覆盖原文金额、时间与透传尾数的跨句保护、标点和读法差异、时间戳修订、迟到事件和音频出口上限。模拟对话验证听完“预约时间”后，会话和下一轮模型输入都保留至“预约时间”。浏览器播放偏差和实际音色仍需按[固定话术](../apps/voice-agent/README.md#固定话术复验)复验。
- **复验条件** 按[语音代理规约](./specs/voice-agent.md#流式数字识别与回滚)验证不同分块下的读法、句中打断后保留的原文、下一轮模型输入和缓冲时延。分别复测 T02、T03、T05，回归其余三项及插话停播时限。
- **2026-12-24 真人复验** 在 `1c203b9` 上按 T02 话术测试三轮，实际听到的末字分别为“话”“电”“间”。三轮助手历史和下一轮模型输入均与听感一致，未发现开场白字词时间戳重叠或关键时间戳迟到。第二轮复述少播“电”，第三轮模型重复了用户指令。

**#8 待办**　按[固定话术](../apps/voice-agent/README.md#固定话术复验)分别核对实际听感、历史、模型输入与输出、复述音频。

- [ ] 排查复述尾字遗漏。对照逗号后剩余 1～5 个汉字的情况，采集复述阶段的 TTS 请求分块、字词时间戳和音频时长，确认“电”在哪一步丢失。
- [ ] 复测模型误复述用户指令的情况，单独记录模型回答与已提交助手历史的差异。
- [ ] 跟踪偶发连续漏掉 3～5 个字的反馈。本次三轮未复现，复现时按同一轮的播放位置和字词时间戳定位。
- [ ] 真人复验 T03 预约时间、T05 金额与时间及 T06 连续打断。核对插话能否及时停播，已完整播出的关键值须保留，未播完的值不得提前写入历史。

#### ✅ 语音代理内部重构

- **范围** 在 `context-rollback-dev` 现有回滚实现上拆分领域、应用、适配器和启动装配。参见[依赖约束](./specs/voice-agent.md#依赖约束)、[模块架构](./architecture/voice-agent.md)和 [ADR-002](./adr/002-voice-agent-ports.md)。
- **验收** 保留原有 134 项自动化用例，通过分层依赖检查和无 SDK 的会话、合成测试。沿用现有启动命令、配置及跨端契约。浏览器真人验收单独跟踪在 #8。
- **2026-12-23 自动化验证** 保留原有 134 项测试，新增 12 项，合计 146 项通过。禁用第三方包后，领域与应用的 13 个模块均可单独导入。Worker 命令行帮助可正常加载。

**规约核对待办**　[语音规约](./specs/voice-agent.md#三核心行为不变量)要求 Metadata 异常告警带 `[Metadata]` 标签。[解析器](../apps/voice-agent/src/voice_agent/interfaces/livekit/metadata_parser.py)已记录警告，但标签仅见于解析结果的 INFO 日志。后续补齐告警标签，并在[解析测试](../apps/voice-agent/tests/interfaces/test_metadata_parser.py)同时校验日志级别与标签。

#### ⬜ Issue #9 `[voice-agent]` 构建主子智能体星型 DAG 调度器

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `agent-scheduling-dev`（计划） | **状态** 开放
- **关联文档** [语音规约](./specs/voice-agent.md)、[模块架构](./architecture/voice-agent.md)、[系统概览](./architecture/system-overview.md)
- **验收标准** 由一个主智能体调度多个子智能体，支持接通、客户说话、定时、定轮和挂断五类触发事件，并能配置子智能体串行或并行执行。[GitHub Issue #9](https://github.com/charles-xue/vox-agent/issues/9)

#### ⬜ Issue #10 `[voice-agent]` 实现子智能体超时截断、KV 缓存与降级

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `agent-timeout-dev`（计划） | **状态** 开放 | **附加标签** `perf`
- **关联文档** [语音规约](./specs/voice-agent.md)、[模块架构](./architecture/voice-agent.md)、[系统概览](./architecture/system-overview.md)
- **验收标准** 支持 **300–500 ms** 超时、KV 缓存和 `backupPrompt` 降级。模拟子智能体延迟 **1 秒** 时，主智能体在 **500 ms** 时自动降级回复，耗时任务转入异步旁路。[GitHub Issue #10](https://github.com/charles-xue/vox-agent/issues/10)

#### ⬜ Issue #11 `[voice-agent]` 为耗时工具调用增加异步垫词

- **模块标签** `mod:voice-agent` | **优先级** `P1-normal` | **开发分支** `tool-progress-prompts-dev`（计划） | **状态** 开放
- **关联文档** [语音规约](./specs/voice-agent.md)、[模块架构](./architecture/voice-agent.md)
- **验收标准** 模拟查单工具耗时超过 **500 ms** 时，先播报简短的查询提示，拿到结果后自然接续。[GitHub Issue #11](https://github.com/charles-xue/vox-agent/issues/11)

---

## Milestone 3: v0.3 - 分层知识工程与策略飞轮闭环（待完成）

**里程碑目标** 在星型调度中接入知识与策略子智能体，支撑通话中的快速知识召回和分阶段策略拼装，并通过离线 LLM-as-a-judge 评估策略效果。[GitHub 里程碑 3](https://github.com/charles-xue/vox-agent/milestone/3)

### 开发节点（Issues）

#### ⬜ Issue #12 `[voice-agent]` 实现三级知识分层与多路召回

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `layered-knowledge-dev`（计划） | **状态** 开放
- **关联文档** [`specs/voice-agent.md`](./specs/voice-agent.md)、[`architecture/system-overview.md`](./architecture/system-overview.md)
- **验收标准** 内置开源示例知识库，按会话层、AIDA 阶段层与场景层管理知识。关键词检索和向量检索并行执行，并在 **300 ms** 内返回。到达时限时按优先级截断并返回已有结果。[GitHub Issue #12](https://github.com/charles-xue/vox-agent/issues/12)

#### ⬜ Issue #13 `[voice-agent]` 实现策略子智能体与渐进式槽位拼装

- **模块标签** `mod:voice-agent` | **优先级** `P0-blocker` | **开发分支** `sales-strategy-dev`（计划） | **状态** 开放
- **关联文档** [`specs/voice-agent.md`](./specs/voice-agent.md)、[`architecture/system-overview.md`](./architecture/system-overview.md)
- **验收标准** 将销售意图映射到策略和素材。主智能体根据子智能体返回的信号选择模板并逐步填槽，最终提示词只包含当前销售阶段需要的指令。[GitHub Issue #13](https://github.com/charles-xue/vox-agent/issues/13)

#### ⬜ Issue #14 `[voice-agent]` 开发离线策略抽取与 Teacher 模型评测脚本

- **模块标签** `mod:voice-agent` | **优先级** `P1-normal` | **开发分支** `strategy-evaluation-dev`（计划） | **状态** 开放
- **关联文档** [`specs/voice-agent.md`](./specs/voice-agent.md)
- **验收标准** 输入历史通话 JSON，经强推理 Teacher 模型执行 LLM-as-a-judge，自动生成策略命中归因、效果评分与缺口建议报告。[GitHub Issue #14](https://github.com/charles-xue/vox-agent/issues/14)

---

## Milestone 4: v0.4 - 客户记忆、可观测性与开源发布（待完成）

**里程碑目标** 实现客户信息在多次通话间的持久化和回用，提供实时延迟与子智能体信号的可视化，并完善 GitHub 开源发布所需的文档和演示。[GitHub 里程碑 4](https://github.com/charles-xue/vox-agent/milestone/4)

### 开发节点（Issues）

#### ⬜ Issue #15 `[call-control]` 设计客户档案、通话纪要与意向等级持久化接口

- **模块标签** `mod:call-control` | **优先级** `P0-blocker` | **开发分支** `customer-memory-dev`（计划） | **状态** 开放
- **关联文档** [`specs/call-control.md`](./specs/call-control.md)、[`specs/contracts.md`](./specs/contracts.md)、[`architecture/call-control.md`](./architecture/call-control.md)
- **验收标准** 挂断后由 `voice-agent` 通过 Webhook 回传通话纪要，`call-control` 将纪要持久化。再次拨打同一客户时，将相关历史上下文注入 LiveKit Room Metadata。[GitHub Issue #15](https://github.com/charles-xue/vox-agent/issues/15)

#### ⬜ Issue #16 `[dialer-console]` 增加实时延迟瀑布图与子智能体监控

- **模块标签** `mod:dialer-console` | **优先级** `P1-normal` | **开发分支** `latency-waterfall-dev`（计划） | **状态** 开放
- **关联文档** [`specs/dialer-console.md`](./specs/dialer-console.md)、[`specs/contracts.md`](./specs/contracts.md)、[`architecture/system-overview.md`](./architecture/system-overview.md)
- **验收标准** 通过 LiveKit DataChannel 实时展示子智能体信号，以及每轮 VAD、ASR、LLM、TTS 和子智能体耗时（毫秒），并显示端到端 **P50** 和 **P95** 延迟。[GitHub Issue #16](https://github.com/charles-xue/vox-agent/issues/16)

#### ⬜ Issue #17 `[docs]` 记录架构决策、录制演示并完善发布 README

- **模块标签** 跨模块（`docs`） | **优先级** `P0-blocker` | **开发分支** `open-source-release-dev`（计划） | **状态** 开放
- **关联文档** [`README.md`](../README.md)、[`architecture/system-overview.md`](./architecture/system-overview.md)、[`adr/`](./adr/)
- **验收标准** 交付架构决策记录（ADR）。README 包含架构图、一键启动步骤、实测延迟数据表，以及演示打断回滚和实时监控的 GIF。[GitHub Issue #17](https://github.com/charles-xue/vox-agent/issues/17)
