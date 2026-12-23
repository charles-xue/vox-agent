# VoxAgent 研发协作规范

本文档定义 VoxAgent 仓库的分支管理、DDD 命名原则、提交规范与 SDD（规范驱动开发）协作流程。

---

## 一、Git 分支与工作流规范

### 1. 分支模型
采用轻量化主干协作模型：
- **`main`**：稳定主干分支，随时保持可运行与通过验收的状态，不直接在 `main` 上提交开发中间态代码。
- **特性/模块开发分支**：统一从 `main` 切出，完成节点验收后合并回 `main`。

### 2. 分支命名规则（强制）
所有开发分支统一采用 **`{feature}-dev`** 格式命名（全小写字母，多词之间用短横线 `-` 连接）：

| 开发场景 / 节点 | 分支命名示例 | 说明 |
|---|---|---|
| Issue #1 基础设施初始化 | `infra-dev` | 容器编排、Makefile、目录骨架 |
| Issue #2 通话控制服务 | `call-control-dev` | 通话生命周期控制、Room Metadata 与 Token 签发 |
| Issue #3 实时语音代理 | `voice-agent-dev` | VAD + ASR + LLM + TTS 实时语音管道 |
| Issue #4 拨号与字幕台 | `dialer-console-dev` | 网页模拟外呼、静音/挂断与实时双向字幕 |
| 后续细分业务特性 | `{feature}-dev`（如 `barge-in-dev`、`call-state-dev`） | 以业务特性语义命名，不带个人姓名缩写或技术栈前缀 |

---

## 二、DDD 业务命名与分层规范

### 1. `apps/` 模块命名原则（严禁技术栈命名）
`apps/` 下的每个子目录代表一个独立的**业务限界上下文（Bounded Context）或核心业务端**，必须以**业务职责**命名，**禁止**使用编程语言、框架或泛化技术词命名：

- ✅ **正确示例**：`call-control`（通话控制）、`voice-agent`（语音对话代理）、`dialer-console`（拨号控制台）
- ❌ **错误示例**：`java-control`、`springboot-api`、`python-agent`、`web`、`frontend`

模块内部的子包（Package / Module）同样遵循业务语义命名（例如使用 `call`、`script`、`session`，避免 `util2`、`common_impl` 等无意义命名）。

### 2. 领域驱动设计（DDD）四层依赖约束
对于核心控制域（如 `apps/call-control`），严格执行单向依赖保护领域模型纯净度：

```text
interfaces (HTTP Controller / DTO)
    │
    ▼
application (UseCase 编排 / Port 接口定义)
    │
    ▼
domain (聚合根 Call / 值对象 / 状态机 / 领域规则 —— 纯业务，零框架与外部 SDK 依赖)
    ▲
    │ (依赖倒置：实现 domain/application 定义的 Port)
infrastructure (LiveKit SDK 适配 / MySQL 仓储实现 / Redis 适配)
```

### 3. 语音代理的端口与适配器

在 `apps/voice-agent` 下，业务包位于 `src/voice_agent/`，测试位于与 `src/` 同级的 `tests/`。依赖约束见[模块规约](./specs/voice-agent.md#二模块内部结构)，设计依据见 [ADR-002](./adr/002-voice-agent-ports.md)。

- 业务规则放入 `domain`，用例和所需端口放入 `application`。两层只使用 Python 标准库和允许的内部包。
- `interfaces` 接收外部输入，`infrastructure` 实现外部操作。通过 `bootstrap` 装配两侧，避免在 Agent 回调中选择供应商。
- 变更端口时同时检查调用方、适配器和测试替身。[分层测试](../apps/voice-agent/tests/architecture/test_dependencies.py)检查静态依赖，行为与取消路径按[验证基线](./specs/voice-agent.md#四测试与验证基线)回归。

---

## 三、Commit Message 规范

遵循 **Conventional Commits** 格式：

```text
<type>(<scope>): <subject>
```

- **`<type>`**：
  - `feat`：新增业务功能
  - `fix`：修复缺陷
  - `refactor`：重构（不改变外部行为）
  - `test`：补充或修改测试
  - `chore`：构建工具、依赖、基础设施配置变更
- **`<scope>`**：与仓库目录/业务模块一致，取值范围为 `infra`、`call-control`、`voice-agent`、`dialer-console`（跨模块变更可省略或写根模块）。
- **`<subject>`**：简明祈使句（英文或中文保持仓库统一，不超过 72 字符，末尾不加句号）。
- **示例**：
  - `chore(infra): initialize local development environment`
  - `feat(call-control): implement start call endpoint and token issuance`
  - `feat(voice-agent): add streaming asr-llm-tts voice pipeline`

---

## 四、SDD（规范驱动开发）交付与合并检查清单

编码前按[变更范围对照表](./doc-guidelines.md#编码前)确定要先更新的文档。合并回 `main` 前核对以下事项。

1. **规约与架构就地同步**：
   - 跨模块接口或消息变更已在 [`docs/specs/contracts.md`](./specs/contracts.md) 先行更新。
   - 本次涉及模块的业务规则、表结构或状态机已就地更新至对应的 `docs/specs/<module>.md`（涉及架构拓扑变更时同步更新 [`docs/architecture/`](./architecture/)，发生重大架构取舍时追加 [`docs/adr/`](./adr/)）。
2. **忽略文件与密钥检查**：确认 `.gitignore` 已覆盖新增构建产物（如 `target/`、`.venv/`、`__pycache__/`、`node_modules/`、`dist/`），且未误提交 `.env` 或硬编码真实密钥。
3. **测试与进度看板核验**　按模块规约执行测试，在[看板](./milestones.md)区分自动化结果和仍需联调或真人复验的项目。
4. **入口文档与 Agent 护栏同步**：
   - 在对应 `apps/<module>/README.md`（必要时含根 `README.md` 与 `.env.example`）同步补充本地启动命令与环境变量模板。
   - 若涉及工程红线、模块拓扑或核心构建/联调命令变更，**同步更新根目录 [`AGENTS.md`](../AGENTS.md) 与 [`docs/agents.md`](./agents.md)**。
