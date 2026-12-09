# ADR-001：DDD 业务模块命名、Monorepo 边界与本地 LiveKit 网络架构决策

- **状态**：已采纳（Accepted）
- **日期**：2026-12-04
- **关联节点**：Issue #1 (`infra-dev`) 及全局工程基线

---

## 一、背景（Context）

VoxAgent 是一个涉及多端异构协作（后端控制面、实时语音 AI 管道、前端交互台及 WebRTC 媒体基础设施）的外呼对话编排系统。在项目起步阶段需要明确以下三个核心架构问题：
1. 如何组织多技术栈代码仓库及模块命名，使其符合领域驱动设计（DDD）原则？
2. 如何隔离核心通话状态机逻辑与底层基础设施（LiveKit SDK、数据库）？
3. 如何在 Windows + Docker Desktop 本地开发环境下稳定运行带健康检查与 UDP 媒体的 LiveKit 服务？

---

## 二、决策内容（Decisions）

### 决策 1：采用 Monorepo 并严格按 DDD 业务限界上下文命名 `apps/` 模块
- **做法**：废弃早期的 `java-control`、`python-agent`、`web` 等按语言/端命名的目录，统一命名为：
  - `apps/call-control`（通话控制服务）
  - `apps/voice-agent`（实时语音对话代理）
  - `apps/dialer-console`（拨号与字幕控制台）
  - `infra/`（容器运行底座配置）
- **原因**：DDD 强调通用语言（Ubiquitous Language）与业务语义内聚。目录结构首先应表达“系统具备哪些业务能力”，而非“用了什么编程语言”；同时 Monorepo 便于在同一仓库下统一维护跨端契约（[`docs/specs/contracts.md`](../specs/contracts.md)）。

### 决策 2：`call-control` 内部采用四层 DDD 架构与依赖倒置
- **做法**：划分为 `interfaces`、`application`、`domain`、`infrastructure` 四层，`domain` 层不依赖 Spring 与 LiveKit SDK。
- **原因**：外呼系统的核心复杂度在于后续迭代的对话状态机与话术编排规则，将领域模型与外部 SDK 解耦可保证核心规则的高可测性与可演进性。

### 决策 3：本地 LiveKit 容器显式绑定 `node_ip: 127.0.0.1` 并采用 `wget` 健康检查
- **做法**：
  - 在 `infra/livekit/livekit.yaml` 显式声明 `rtc.tcp_port: 7881`、`rtc.udp_port: 7882`、`rtc.use_external_ip: false`、`rtc.node_ip: 127.0.0.1`。
  - 在 `compose.yaml` 中使用 Alpine 内置的 `wget`（而非镜像缺失的 `curl`）执行 HTTP 探活。
- **原因**：规避 Windows Docker Desktop 桥接网络下容器返回内部虚拟网段 ICE Candidate 导致宿主机浏览器 WebRTC 无法建连的问题，并保证 `make dev` 的 `--wait` 健康等待可靠收敛。

---

## 三、影响与后果（Consequences）

- **正面影响**：模块职责一目了然，后续扩展新业务域无需重构顶层目录；本地基础环境一条 `make dev` 即可幂等拉起并完成健康校验。
- **约束代价**：`infra/livekit/livekit.yaml` 当前针对本机 `127.0.0.1` 联调优化；若未来需跨局域网真机测试或上云部署，需独立提供测试/生产环境的 LiveKit 配置覆盖 `node_ip` / `use_external_ip`。
