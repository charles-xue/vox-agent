# VoxAgent 文档撰写与维护规范（SDD + DDD）

本文档规定仓库中 `specs/`、`architecture/`、`adr/`、`milestones.md` 以及 `AGENTS.md` / `docs/agents.md` 的**职责边界、组织粒度、撰写格式与跨里程碑更新纪律**。

---

## 一、文档分类与粒度总表

为避免按 `4 里程碑 × 4 Issue` 切碎文档导致信息漂移与跨里程碑拼接困难，所有研发文档按各自天然生命周期确定粒度，**严禁按 Issue 编号堆叠平行副本**：

| 文档类别 | 存放路径 | 组织粒度 | 维护方式 | 核心回答的问题 |
|---|---|---|---|---|
| **规约（Specs）** | [`specs/`](./specs/) | **1 份跨端契约**（`contracts.md`）+ **每模块 1 份**（`infra` / `call-control` / `voice-agent` / `dialer-console`） | **就地演进**（活文档） | **What**：接口契约是什么？各限界上下文的业务规则、数据表/状态机与不变量是什么？ |
| **架构（Architecture）** | [`architecture/`](./architecture/) | **1 份全局架构**（`system-overview.md`）+ **核心复杂域按需 1 份**（如 `call-control.md`） | **就地演进**（活文档） | **How**：系统拓扑、跨端时序、DDD 四层结构、延迟预算与关键技术避坑点是什么？ |
| **架构决策（ADR）** | [`adr/`](./adr/) | **按重大架构取舍事件触发**（编号递增 `001-*.md`、`002-*.md`） | **只追加**（不覆盖历史） | **Why**：为什么做这项选型/边界/协议取舍？放弃了什么？带来什么代价？ |
| **里程碑看板** | [`milestones.md`](./milestones.md) | 全项目 **1 份**（按 M1–M4 组织 Issue） | 随进度勾选与追加 | **When & Scope**：每个里程碑拆解哪些 Issue、对应的验收标准与完成状态是什么？ |
| **Agent 上下文** | 根 [`../AGENTS.md`](../AGENTS.md) & [`agents.md`](./agents.md) | 根目录 **1 份精简版** + `docs/` **1 份完整版** | **双向同步更新** | **Guardrails**：AI Coding Agent 编码前必须遵守哪些工程红线与环境约束？ |

---

## 二、各类文档撰写规范

### 1. `specs/`（SDD 规约文档）
- **`specs/contracts.md`（跨端共享契约）**：
  - 定义跨两个及以上模块交互的 HTTP 接口（路径、请求/响应字段、类型、长度上限、错误码）、LiveKit 房间/身份命名、Room Metadata JSON 结构以及实时字幕/事件协议。
  - **契约先行红线**：任何跨模块字段或协议变更，必须第一步修改本文件。
- **`specs/{module}.md`（单模块业务规约）**：
  - 仅描述该限界上下文自身的职责、领域不变量/状态机、数据库表结构（或目录职责）与自动化测试/构建验证命令。
  - **单一真值（SSOT）禁令**：模块规约中涉及跨端请求体、Metadata 或字幕字段时，**只用相对链接指向 `./contracts.md` 对应章节，严禁重复复制粘贴 JSON 示例或字段表格**。
  - **无时间前缀与状态标记**：文件名不带 `m1-` 或 `issue-x-` 前缀；文档内不维护“待实施/已完成”状态（进度统一由 [`milestones.md`](./milestones.md) 维护）。

### 2. `architecture/`（架构设计文档）
- **`architecture/system-overview.md`**：维护全局 DDD Context Map、端到端核心交互时序图（Mermaid `sequenceDiagram`）与系统级非功能预算（如 `1000ms` 端到端语音响应预算）。
- **`architecture/{core-module}.md`**：仅针对内部具有多层解耦、复杂状态流转或外部一致性要求的模块（如 `call-control`）单独建档；职责薄、结构直观的模块直接在其 `specs/{module}.md` 描述即可，不强行凑齐每模块一份架构文档。
- 撰写侧重点为**组件依赖关系、外部副作用顺序（一致性考量）及已验证的底层 SDK/环境避坑要点**，不写一次性的“Step 1~Step 5 开发排期表”。

### 3. `adr/`（架构决策记录）
- **触发条件**（满足其一才新建，绝不按 Issue 硬凑）：
  1. 跨模块边界划分、仓库组织或 DDD 分层原则的确立与调整；
  2. 核心框架、数据库、媒体底座或通信协议的选型与替换；
  3. 为解决特定跨平台/网络/一致性难题而引入的非直观技术约束（如本地 Docker WebRTC `node_ip: 127.0.0.1`）。
- **固定结构**：统一包含 **状态与关联节点**、**一、背景（Context）**、**二、决策内容（Decisions：做法 + 原因）**、**三、影响与后果（Consequences：正面收益 + 约束代价）**。
- **不可变原则**：已采纳的 ADR 不做事后篡改；若后续里程碑推翻了旧决策，新增一篇新编号 ADR，并将旧 ADR 的状态更新为 `已取代（Superseded by ADR-00X）`。

### 4. `AGENTS.md` 与 `docs/agents.md`（双层同步规范）
- **根目录 [`../AGENTS.md`](../AGENTS.md)**：供各类 AI Coding Agent 启动会话时自动发现并加载，**必须保持高度精炼**（控制在 50 行以内），仅保留项目拓扑、硬性红线、常用验证命令与指向 `docs/` 的导航链接，避免挤占上下文窗口。
- **[`docs/agents.md`](./agents.md)**：保留完整的工程红线细则、SDD 读写纪律与 Windows + WSL + Docker + JDK 17 本地执行环境提示。
- **同步纪律**：每当分支规则、模块拓扑、核心构建/联调命令或 SDD 目录结构发生变化时，**必须在同一提交中同步更新根目录 `AGENTS.md` 与 `docs/agents.md`**。

---

## 三、跨里程碑迭代的文档更新工作流

在推进新里程碑（如 M2–M4）下的任意 Issue 时，统一按以下四步维护文档：

1. **立项拆解（改 `milestones.md`）**：在 [`milestones.md`](./milestones.md) 明确该里程碑下各 Issue 的目标、分支名与可量化验收标准。
2. **动工前对齐规约（改 `specs/`）**：
   - 若涉及跨端接口/协议调整，先在开发分支更新 [`specs/contracts.md`](./specs/contracts.md)；
   - 在目标模块的 `specs/{module}.md` 中就地更新目标状态机、数据表结构或业务规则，作为编码与编写测试的依据。
3. **实现与架构同步（改 `architecture/` & `adr/`）**：
   - 编码并补齐单测/集成测试；
   - 若模块分层组件、交互时序或一致性顺序发生变化，就地更新 `architecture/`；若引入了重大架构决策，追加一篇 `adr/00X-*.md`。
4. **交付收口（核对入口与同步规则）**：
   - 在 [`milestones.md`](./milestones.md) 勾选对应 Issue 状态；
   - 检查是否新增了环境变量、启动命令或工程红线——若有，同步更新 `.env.example`、`README.md`（根与子模块）以及**根目录 `AGENTS.md` + `docs/agents.md`**。
