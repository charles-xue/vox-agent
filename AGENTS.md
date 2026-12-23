# VoxAgent — AI Agent 研发护栏（精简版）

> **同步约束**：本文件为根目录自动加载的精简上下文，完整细则与本地环境排障见 [`docs/agents.md`](./docs/agents.md)。修改工程红线、模块拓扑、核心命令或文档结构时，**必须同步更新本文件与 `docs/agents.md`**。

编写代码、创建开发分支或修改配置前，先阅读 [`docs/agents.md`](./docs/agents.md) 和 [`docs/contributing.md`](./docs/contributing.md)，并按[文档索引](./docs/README.md)查阅对应模块的规约。

## 1. 模块拓扑（DDD 限界上下文）

- [`apps/call-control`](./apps/call-control/)：通话控制服务（Java 17 / Spring Boot 3.3 / MyBatis-Plus / Flyway），严格遵循 `interfaces → application → domain ← infrastructure` 四层结构。
- [`apps/voice-agent`](./apps/voice-agent/)：实时语音对话代理（Python 3.11+ / `livekit-agents` / Silero VAD + 流式 ASR/LLM/TTS）。采用[端口与适配器](./docs/architecture/voice-agent.md)，领域与应用仅依赖标准库和内层业务包，外部实现由 `bootstrap` 装配。
- [`apps/dialer-console`](./apps/dialer-console/)：拨号与实时字幕控制台（TypeScript / Vite / React / Mantine / `livekit-client`）。
- [`infra/`](./infra/) & [`compose.yaml`](./compose.yaml)：本地实时媒体与存储底座（LiveKit + Redis + MySQL）及多端联调脚本。

## 2. 硬性工程红线

1. **分支与提交**：开发分支一律命名为 `{feature}-dev`；Commit 遵循 `<type>(<scope>): <subject>`（`scope` 取 `infra` / `call-control` / `voice-agent` / `dialer-console`，详见 [`docs/contributing.md`](./docs/contributing.md)）。
2. **DDD 业务命名与纯净度**：严禁使用 `java-control`、`python-agent`、`web` 等技术栈目录/包名；`apps/call-control` 的 `domain` 层**零外部框架与 SDK 依赖**（纯 Java）。
3. **SDD 契约先行与活文档纪律**（详见 [`docs/doc-guidelines.md`](./docs/doc-guidelines.md)）：
   - 动工前先读[跨端契约](./docs/specs/contracts.md)与对应模块规约，再按[变更范围](./docs/doc-guidelines.md#编码前)先更新受影响的规约与架构。重大取舍追加 ADR。
   - 跨端接口、Room Metadata 或字幕协议变更，**必须先改 `docs/specs/contracts.md`**；所有 `specs/` 与 `architecture/` 均就地演进，**禁止按 Issue 新建平行规约或跨文档复制粘贴 JSON**。
4. **密钥与配置安全**。真实密钥只保存在本地配置中，`.env` 严禁入库。新增配置项须在 [`.env.example`](./.env.example) 提供安全占位值，并同步更新对应 `README.md`。
5. **本地 WebRTC 网络红线**：勿随意改动 [`infra/livekit/livekit.yaml`](./infra/livekit/livekit.yaml) 中的 `rtc.node_ip: 127.0.0.1` 与 `rtc.use_external_ip: false`。

## 3. 常用联调与验证命令

- **一键四端联调**：`make all`，本地已有 `start.ps1` 时也可执行 `.\start.ps1`。仅拉起基础容器用 `make dev`（WSL 下用 `wsl.exe -d Ubuntu-22.04 -- make dev`）。
- **`call-control` 测试**（需 JDK 17）：`mvn -f apps/call-control/pom.xml test`
- **`voice-agent` 测试**：`python -m uv run --directory apps/voice-agent pytest -v`
- **`dialer-console` 构建校验**：`npm --prefix apps/dialer-console run build`

## 4. 文档导航索引

`docs/` 已纳入版本控制，具体文件以当前 Git 跟踪状态为准。

- 文档总览：[`docs/README.md`](./docs/README.md) ｜ 进度看板：[`docs/milestones.md`](./docs/milestones.md) ｜ 撰写规范：[`docs/doc-guidelines.md`](./docs/doc-guidelines.md)
- [架构概览](./docs/architecture/system-overview.md) ｜ [控制域架构](./docs/architecture/call-control.md) ｜ [语音代理架构](./docs/architecture/voice-agent.md) ｜ [ADR-002](./docs/adr/002-voice-agent-ports.md)
