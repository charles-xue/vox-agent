# VoxAgent 研发与规约文档索引（DDD + SDD）

> **说明**：本目录采用 **DDD（领域驱动设计）+ SDD（规范驱动开发）** 组织，严格分离**“空间维度·系统现态活文档（`specs/`、`architecture/`）”**、**“决策维度·只追加记录（`adr/`）”**与**“时间维度·里程碑进度（`milestones.md`）”**。

---

## 一、目录结构与职责

```text
VoxAgent/
├── AGENTS.md                            # 根目录精简版 AI Agent 护栏（自动加载，与 docs/agents.md 同步更新）
└── docs/
    ├── README.md                        # 文档总览与导航索引（本文件）
    ├── doc-guidelines.md                # 文档撰写与维护规范（粒度原则、SSOT 禁令、跨里程碑更新流程）
    ├── milestones.md                    # 【进度唯一看板】M1–M4 里程碑目标、Issue 拆解与验收状态
    ├── contributing.md                  # 研发协作规范：{feature}-dev 分支、DDD 分层、Commit 与合并检查
    ├── agents.md                        # AI Coding Agent 协作上下文与本地环境排障完整版
    │
    ├── specs/                           # 【SDD 规约 · 活文档】跨端契约 + 各业务模块规约，随迭代就地演进
    │   ├── contracts.md                 # 跨模块核心契约：HTTP 接口、LiveKit Room Metadata、实时字幕协议
    │   ├── infra.md                     # 基础设施与联调底座规约（Compose / LiveKit / Makefile / start.ps1）
    │   ├── call-control.md              # 通话控制服务模块规约（领域规则、call_record 表结构、分层约束）
    │   ├── voice-agent.md               # 实时语音对话代理模块规约（语音管道、多供应商策略、遥测日志）
    │   └── dialer-console.md            # 拨号与字幕控制台模块规约（通话 UI 状态机、播放保障、错误反馈）
    │
    ├── architecture/                    # 【架构设计 · 活文档】全局与核心复杂域架构，随迭代就地演进
    │   ├── system-overview.md           # 系统拓扑、DDD Context Map、端到端时序与 1s 延迟预算
    │   ├── voice-agent.md               # 语音代理端口、适配器与任务生命周期
    │   └── call-control.md              # 通话控制域 DDD 四层组件拓扑、一致性时序与技术维护要点
    │
    └── adr/                             # 【架构决策记录 · 只追加】仅记录重大且高代价的架构取舍
        ├── 001-infra-and-ddd-naming.md  # ADR-001：DDD 业务模块命名、Monorepo 边界与本地 LiveKit 网络决策
        └── 002-voice-agent-ports.md     # ADR-002：语音代理分层与端口选择
```

---

## 二、开发入口

先查[进度看板](./milestones.md)与[协作规范](./contributing.md)，再按[编码前对照表](./doc-guidelines.md#编码前)确认本次变更涉及的文档。跨端行为统一查[共享契约](./specs/contracts.md)和[系统概览](./architecture/system-overview.md)。

| 模块 | 业务规则与验收基线 | 架构与决策 | 运行和验证 |
|---|---|---|---|
| 通话控制 | [控制域规约](./specs/call-control.md) | [控制域架构](./architecture/call-control.md) · [ADR-001](./adr/001-infra-and-ddd-naming.md) | [服务指南](../apps/call-control/README.md) |
| 语音代理 | [语音规约](./specs/voice-agent.md) | [端口与适配器](./architecture/voice-agent.md) · [ADR-002](./adr/002-voice-agent-ports.md) | [Worker 指南](../apps/voice-agent/README.md) |
| 拨号控制台 | [控制台规约](./specs/dialer-console.md) | [端到端时序](./architecture/system-overview.md#二端到端通话交互时序) | [控制台指南](../apps/dialer-console/README.md) |
| 联调底座 | [基础设施规约](./specs/infra.md) | [ADR-001](./adr/001-infra-and-ddd-naming.md) | [四端联调](../README.md#四端联调) |

## 三、SDD 核心准则速查

完整撰写格式与迭代流程请阅读 [`doc-guidelines.md`](./doc-guidelines.md)：

1. **契约先行，单一真值（SSOT）**：跨端 HTTP 接口、Room Metadata 与字幕协议**仅**在 [`specs/contracts.md`](./specs/contracts.md) 定义；各模块规约只用链接引用，不重复粘贴 JSON。
2. **活文档就地演进，不按 Issue 堆叠副本**：功能迭代时直接更新对应的 `specs/*.md` 与 `architecture/*.md`；研发进度与验收状态仅在 [`milestones.md`](./milestones.md) 维护。
3. **双层 Agent 护栏同步**：修改工程红线、目录拓扑或核心命令时，必须同步更新根目录 [`../AGENTS.md`](../AGENTS.md) 与 [`agents.md`](./agents.md)。
