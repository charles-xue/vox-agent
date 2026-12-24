# AI Agent 研发上下文与护栏约束（完整版）

> **双层同步机制**：本文件是 AI Coding Agent 协作约束的完整参考手册；仓库根目录的 [`../AGENTS.md`](../AGENTS.md) 是由此提炼的高信噪比自动加载摘要版。**任何工程红线、目录结构、核心命令或 SDD 流程变更，必须同时更新根目录 `AGENTS.md` 与本文件。**

编写代码、创建开发分支或修改配置前，必须先阅读本文件和[研发协作规范](./contributing.md)，并按[文档索引](./README.md)查阅对应模块的规约。`docs/` 已纳入版本控制，具体文件以当前 Git 跟踪状态为准。

---

## 1. 核心工程红线

1. **分支命名与提交规范**：
   - 分支一律使用 `{feature}-dev`（例如 `infra-dev`、`call-control-dev`、`voice-agent-dev`、`dialer-console-dev`），不使用 `feat/...` 或个人前缀。
   - Commit Message 遵循 Conventional Commits：`<type>(<scope>): <subject>`（详见 [`contributing.md`](./contributing.md)）。
2. **DDD 业务命名**：
   - `apps/` 下的一级目录及内部业务包必须按业务限界上下文命名（`call-control`、`voice-agent`、`dialer-console`），**严禁**出现 `java-control`、`python-agent`、`web` 等以技术栈/语言命名的目录或包。
3. **领域层纯净性**：
   - `apps/call-control` 的 `domain` 层仅允许使用 JDK 标准库，不得引入 Spring 注解、JPA/MyBatis 实体注解、Jackson、LiveKit SDK 类或 HTTP DTO。外部集成一律通过端口与适配器放在 `infrastructure` 层。
   - [语音代理](./architecture/voice-agent.md)沿用 `src/voice_agent/` 与 `tests/` 布局。`domain` 仅依赖标准库与领域包，`application` 仅依赖标准库与应用、领域包。LiveKit 接入放在 `interfaces`，供应商和音频出口放在 `infrastructure`。两侧不相互导入，由 `bootstrap` 装配。变更分层时检查 [ADR-002](./adr/002-voice-agent-ports.md) 和[架构测试](../apps/voice-agent/tests/architecture/test_dependencies.py)。
4. **SDD 规范驱动与活文档纪律**（完整规则见 [`doc-guidelines.md`](./doc-guidelines.md)）：
   - 动工前先阅读跨端契约 [`specs/contracts.md`](./specs/contracts.md) 与目标模块规约（[`specs/infra.md`](./specs/infra.md)、[`specs/call-control.md`](./specs/call-control.md)、[`specs/voice-agent.md`](./specs/voice-agent.md)、[`specs/dialer-console.md`](./specs/dialer-console.md)）。
   - 若需要修改 HTTP 字段、LiveKit Room Metadata 结构或实时字幕协议，**必须先更新 `specs/contracts.md`**，再同步修改关联端代码。
   - 编码前按[变更范围](./doc-guidelines.md#编码前)先更新相关规约与架构。内部重构写清不变的行为、依赖边界和回归基线。重大架构决策按[撰写规范](./doc-guidelines.md)追加 ADR 并更新[文档索引](./README.md)。
   - **禁止按 Issue 堆叠平行规约副本或跨文档复制粘贴 JSON**：所有 `specs/` 与 `architecture/` 均随迭代就地演进；仅在发生重大且高代价的架构取舍时，在 [`adr/`](./adr/) 追加新记录。
5. **敏感信息保护**：
   - 真实密钥只保存在本地配置中。新增配置项必须在根目录 [`.env.example`](../.env.example) 提供安全占位值。
   - `/.env` 已在 [`.gitignore`](../.gitignore) 中忽略，切勿强行提交任何真实凭据。
6. **节点交付同步清单**：
   - 在[进度看板](./milestones.md)分别记录自动化测试、联调和真人复验结果。按变更范围核对[根 README](../README.md)、模块 README 与 [Makefile](../Makefile)。
   - 若涉及工程红线、模块拓扑或核心构建/联调命令变更，同步更新根目录 [`../AGENTS.md`](../AGENTS.md) 与本文件。

---

## 2. 本地环境执行与排障提示（Windows + WSL + Docker）

- **语音代理验证**　在仓库根目录执行 `python -m uv run --directory apps/voice-agent pytest -v`。分层测试与[固定话术复验](../apps/voice-agent/README.md#固定话术复验)的适用范围见[验证基线](./specs/voice-agent.md#四测试与验证基线)。
- **宿主运行环境**：Windows（PowerShell 7），基础服务（Redis、MySQL、LiveKit）通过根目录 [`compose.yaml`](../compose.yaml) 运行。执行 `make all` 可一键四端联调，本地已有 `start.ps1` 时也可执行 `.\start.ps1`。
- **GNU Make 兼容调用**：若本机 PowerShell 未安装 GNU `make`，可通过 `wsl.exe -d Ubuntu-22.04 -- make dev` 调用（详见根 [`README.md`](../README.md)）。
- **JDK 17 切换提示**：`apps/call-control` 基于 Java 17 + Spring Boot 3.3。若本机默认 `JAVA_HOME` 指向旧版 JDK（如 1.8），手动运行 `mvn` 前需在当前会话将 `JAVA_HOME` 指向 JDK 17（`Makefile` 已通过 `CALL_CONTROL_JAVA_HOME` 内置处理）。
- **LiveKit 本地 WebRTC 连通关键配置**：宿主机浏览器与容器内的 LiveKit WebRTC 建连依赖 [`infra/livekit/livekit.yaml`](../infra/livekit/livekit.yaml) 中的 `rtc.node_ip: 127.0.0.1` 与 `rtc.use_external_ip: false`（背景见 [`adr/001-infra-and-ddd-naming.md`](./adr/001-infra-and-ddd-naming.md)），请勿随意改动。
