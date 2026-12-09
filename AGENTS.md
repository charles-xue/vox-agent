# VoxAgent — AI Agent 研发护栏（精简版）

> **同步约束**：本文件为根目录自动加载的精简上下文，完整细则与本地环境排障见 [`docs/agents.md`](./docs/agents.md)。修改工程红线、模块拓扑、核心命令或文档结构时，**必须同步更新本文件与 `docs/agents.md`**。

## 1. 模块拓扑（DDD 限界上下文）

- [`apps/call-control`](./apps/call-control/)：通话控制服务（Java 17 / Spring Boot 3.3 / MyBatis-Plus / Flyway），严格遵循 `interfaces → application → domain ← infrastructure` 四层结构。
- [`apps/voice-agent`](./apps/voice-agent/)：实时语音对话代理（Python 3.11+ / `livekit-agents` / Silero VAD + 流式 ASR/LLM/TTS）。
- [`apps/dialer-console`](./apps/dialer-console/)：拨号与实时字幕控制台（TypeScript / Vite / React / Mantine / `livekit-client`）。
- [`infra/`](./infra/) & [`compose.yaml`](./compose.yaml)：本地实时媒体与存储底座（LiveKit + Redis + MySQL）及多端联调脚本。

## 2. 硬性工程红线

1. **分支与提交**：开发分支一律命名为 `{feature}-dev`；Commit 遵循 `<type>(<scope>): <subject>`（`scope` 取 `infra` / `call-control` / `voice-agent` / `dialer-console`，详见 [`docs/contributing.md`](./docs/contributing.md)）。
2. **DDD 业务命名与纯净度**：严禁使用 `java-control`、`python-agent`、`web` 等技术栈目录/包名；`apps/call-control` 的 `domain` 层**零外部框架与 SDK 依赖**（纯 Java）。
3. **SDD 契约先行与活文档纪律**（详见 [`docs/doc-guidelines.md`](./docs/doc-guidelines.md)）：
   - 动工前先读跨端契约 [`docs/specs/contracts.md`](./docs/specs/contracts.md) 与对应模块规约 `docs/specs/<module>.md`。
   - 跨端接口、Room Metadata 或字幕协议变更，**必须先改 `docs/specs/contracts.md`**；所有 `specs/` 与 `architecture/` 均就地演进，**禁止按 Issue 新建平行规约或跨文档复制粘贴 JSON**。
4. **密钥与配置安全**：严禁硬编码真实密钥，`.env` 严禁入库；新增环境变量须同步更新 [`.env.example`](./.env.example) 与对应 `README.md`。
5. **本地 WebRTC 网络红线**：勿随意改动 [`infra/livekit/livekit.yaml`](./infra/livekit/livekit.yaml) 中的 `rtc.node_ip: 127.0.0.1` 与 `rtc.use_external_ip: false`。

## 3. 常用联调与验证命令

- **一键四端联调**：`.\start.ps1`（或 `make all`）；仅拉起基础容器：`make dev`（WSL 下用 `wsl.exe -d Ubuntu-22.04 -- make dev`）。
- **`call-control` 测试**（需 JDK 17）：`mvn -f apps/call-control/pom.xml test`
- **`voice-agent` 测试**：`python -m uv run --directory apps/voice-agent pytest -v`
- **`dialer-console` 构建校验**：`npm --prefix apps/dialer-console run build`

## 4. 文档导航索引

- 文档总览：[`docs/README.md`](./docs/README.md) ｜ 进度看板：[`docs/milestones.md`](./docs/milestones.md) ｜ 撰写规范：[`docs/doc-guidelines.md`](./docs/doc-guidelines.md)
- 架构概览：[`docs/architecture/system-overview.md`](./docs/architecture/system-overview.md) ｜ 控制域架构：[`docs/architecture/call-control.md`](./docs/architecture/call-control.md)
