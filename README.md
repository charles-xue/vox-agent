# VoxAgent

外呼对话流编排与状态机控制

开发前先查[文档索引](docs/README.md#二开发入口)和[进度看板](docs/milestones.md)，按 [SDD 流程](docs/doc-guidelines.md#编码前)更新受影响的契约、规约与架构，再编写代码和测试。

## 本地开发环境

启动 Docker Desktop 的 Linux 容器引擎，确认 `docker info` 和 `docker compose version` 可用。`make dev` 需要 GNU Make 和支持 `up --wait` 的 Docker Compose V2。

首次启动时，在仓库根目录用 PowerShell 7 执行以下命令。已有 `.env` 时直接从 `make dev` 开始。

```powershell
Copy-Item .env.example .env
make dev
make ps
```

如果 GNU Make 安装在 WSL Ubuntu 22.04 中，且 Docker Desktop 已启用该发行版的 WSL 集成，可以从仓库根目录的 PowerShell 执行以下命令。

```powershell
wsl.exe -d Ubuntu-22.04 -- make dev
wsl.exe -d Ubuntu-22.04 -- make ps
```

如果 WSL 找不到 Linux 版 `docker`，可以在目标后加 `DOCKER=docker.exe`，调用 Windows 版 CLI。两版 CLI 解析的配置挂载路径不同，切换时 Compose 会重建 LiveKit 容器。

`make dev` 在三个服务均通过健康检查后返回。`make logs` 跟踪最近的日志，`make down` 停止并移除容器，保留 MySQL 数据卷。这些目标也支持上面的 WSL 调用方式。

| 服务 | 本地访问方式 |
|---|---|
| LiveKit | `ws://127.0.0.1:7880`，媒体端口为 `7881/TCP` 和 `7882/UDP`。健康检查可访问 `http://127.0.0.1:7880/`。 |
| MySQL | `127.0.0.1:3306`，使用 `.env` 中的应用账号登录 `voxagent` 数据库。 |
| Redis | Compose 网络内使用 `redis:6379`。 |

`.env.example` 中的值供本机开发使用。自定义 LiveKit Key 和 Secret 时可使用字母、数字、短横线和下划线，Secret 至少 32 个字符。MySQL 的数据库和账号在空数据卷首次启动时初始化，已有数据卷的账号和密码需要在 MySQL 中更新。

使用 JDK 17 和 Maven 运行 `make call-control` 可启动通话控制服务。多实例配置和接口验证步骤见 [通话控制服务使用指南](apps/call-control/README.md#本地启动)。

## 四端联调

### 一键启动（单终端彩色聚合日志）

确保 Docker Desktop 已运行且根目录 `.env` 已填好语音供应商密钥（如 `DASHSCOPE_API_KEY`），在仓库根目录执行 `make all`。如果 GNU Make 安装在 WSL，可执行 `wsl.exe -d Ubuntu-22.04 -- make all`。

本地已有 `start.ps1` 时，也可执行 `.\start.ps1`。该脚本优先使用项目根目录的 `.venv`，并可通过 `start.local.json` 为当前启动进程设置 `javaHome`、`mavenBin` 和 `mysqlPort`。这两个文件均由 Git 忽略。

该命令会自动拉起并等待 Docker 基础服务（LiveKit / MySQL / Redis）通过健康检查，随后在当前终端并行启动全部三个应用服务，以不同颜色前缀区分日志（青色 `[call-control]`、洋红 `[voice-agent]`、绿色 `[dialer-console]`），按一次 `Ctrl+C` 即可统一停止全部应用进程。

### 分终端单独启动（按模块调试时使用）

1. 在仓库根目录准备 `.env` 后运行 `make dev`，等待 LiveKit、MySQL 和 Redis 就绪。
2. 在独立终端运行 `mvn -f apps/call-control/pom.xml spring-boot:run`。也可以用 `make call-control` 一次完成前两步。
3. 在 `.env` 中配置语音与大模型供应商密钥（默认预设 `VOICE_AGENT_PROVIDER=dashscope` 仅需填写 `DASHSCOPE_API_KEY`），首次使用执行 `python -m uv sync --directory apps/voice-agent` 安装依赖后，在新终端运行 `make voice-agent`（或 `python -m uv run --directory apps/voice-agent voice-agent dev`）注册到 LiveKit 服务。多供应商切换详见 [实时语音对话代理使用指南](apps/voice-agent/README.md)。
4. 使用 Node.js 22.12+，在根目录运行 `npm --prefix apps/dialer-console ci`。之后可运行 `make dialer-console`，也可用 `npm --prefix apps/dialer-console run dev` 直接启动。打开 `http://127.0.0.1:5173`，点击“模拟外呼”（可选自定义音色与话术）并允许使用麦克风。

语音代理就绪后，可听到开场问候并看到字幕。完成三轮问答，再测试播报中途打断、静音和挂断。控制台的单独启动与错误排查见 [拨号与字幕控制台](apps/dialer-console/README.md)。

## 仓库结构

`apps/` 下按业务限界上下文（DDD）命名划分服务模块：

- [通话控制服务](apps/call-control/README.md)（`call-control`）管理外呼会话用例、话术配置下发和 Token 签发，按 DDD 四层组织。
- [实时语音对话代理](apps/voice-agent/README.md)（`voice-agent`）负责房间自动接入与实时语音对话，内部采用[轻量 DDD 与端口适配器架构](docs/architecture/voice-agent.md)。默认百炼 CosyVoice 支持[双向流式合成、中文数字读法与字级回滚](apps/voice-agent/README.md#双向流式合成与字级回滚)，可使用[固定话术](apps/voice-agent/README.md#固定话术复验)复验打断后的上下文。
- [拨号与字幕控制台](apps/dialer-console/README.md)（`dialer-console`）提供模拟拨号、通话控制与实时双向字幕界面。
- [LiveKit 配置](infra/livekit/livekit.yaml) 定义本地实时媒体服务。
