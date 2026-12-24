# 基础设施与联调底座规约（`infra`）

- **关联目录与入口**：[`../../infra/`](../../infra/)、[`../../compose.yaml`](../../compose.yaml)、[`../../Makefile`](../../Makefile)、[`../../.env.example`](../../.env.example)
- **关联架构决策**：[`../adr/001-infra-and-ddd-naming.md`](../adr/001-infra-and-ddd-naming.md)

> **职责边界**　仓库根目录 `infra/` 负责容器化基础服务与本地联调进程编排。[通话控制](../architecture/call-control.md)与[语音代理](../architecture/voice-agent.md)各自的 `infrastructure` 包只承载模块内部的技术适配器。供应商协议和音频出口适配归语音代理维护。

---

## 一、Docker Compose 基础服务规格

通过 `docker compose up -d --wait` 一键拉起并等待全部容器健康就绪：

| 服务名 | 镜像版本 | 宿主机端口映射 | 职责与配置 | 健康检查策略 |
|---|---|---|---|---|
| `redis` | `redis:7.4-alpine` | 仅 Compose 内网 (`redis:6379`) | LiveKit 节点协调与房间状态存储 | `redis-cli ping \| grep -qx PONG` |
| `mysql` | `mysql:8.4` | `127.0.0.1:3306:3306` | 挂载 `mysql-data` 命名卷持久化；按 `.env` 初始化 `voxagent` 库与应用账号 | 应用账号执行 `SELECT 1` |
| `livekit` | `livekit/livekit-server:v1.13.11` | `7880:7880/tcp`、`7881:7881/tcp`、`7882:7882/udp` | 挂载 `infra/livekit/livekit.yaml`；通过 `LIVEKIT_KEYS` 注入凭据；依赖 `redis` 健康 | `wget -qO- http://127.0.0.1:7880/ >/dev/null`（Alpine 镜像无 `curl`） |

### 本地 WebRTC 网络约束（Windows + Docker Desktop）
`infra/livekit/livekit.yaml` 必须保持 `rtc.use_external_ip: false` 与 `rtc.node_ip: 127.0.0.1`，确保容器向宿主机浏览器与本地 Worker 返回 `127.0.0.1` 的 ICE Candidate（详见 [`ADR-001`](../adr/001-infra-and-ddd-naming.md)）。

---

## 二、统一研发与联调命令入口

根目录的 `make all` 调用 `infra/dev_all.py` 启动联调。本地保留 `start.ps1` 的开发者也可执行 `.\start.ps1`，该脚本由 Git 忽略。

| 命令入口 | 行为规约 |
|---|---|
| `make all` / 本地 `.\start.ps1` | 先确保 Docker 基础服务健康就绪，再在单终端并行拉起 `call-control`、`voice-agent`、`dialer-console` 并按彩色前缀聚合日志，`Ctrl+C` 统一退出 |
| `make dev` | 执行 `docker compose up -d --wait`，幂等等待 `redis`、`mysql`、`livekit` 全部 `healthy` |
| `make call-control` | 依赖 `dev` 就绪后，以 JDK 17 启动 Spring Boot 通话控制服务 |
| `make voice-agent` | 依赖 `dev` 就绪后，通过 `uv` 启动 Python 实时语音 Worker |
| `make dialer-console` | 启动前端 Vite 开发服务器（`http://127.0.0.1:5173`） |
| `make ps` / `make logs` / `make down` | 查看容器状态 / 追踪容器日志 / 停止并移除容器（保留 `mysql-data` 数据卷） |

---

## 三、环境变量与密钥红线

1. 所有服务均支持从根目录 `.env` 读取本地配置（进程显式导出的同名环境变量优先级更高）。
2. 新增任何配置项时，必须同步在 `.env.example` 中提供不含真实密钥的占位默认值。
3. `/.env` 在 `.gitignore` 中严格忽略，严禁提交任何供应商 API Key 或真实凭据。
