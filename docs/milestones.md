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

## 后续里程碑规划占位（M2 – M4）

> 新增后续里程碑节点时，在此处按 `infra` / `call-control` / `voice-agent` / `dialer-console` 拆解 Issue 与验收标准，并按 [`doc-guidelines.md`](./doc-guidelines.md) 第三节流程就地演进 `specs/`、`architecture/` 及追加必要的 `adr/`。
