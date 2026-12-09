# 通话控制服务模块规约（`call-control`）

- **模块路径**：[`../../apps/call-control/`](../../apps/call-control/)
- **对外契约（SSOT）**：[`./contracts.md`](./contracts.md)（第一节 HTTP 接口契约 & 第二节 LiveKit Room Metadata 契约）
- **内部架构设计**：[`../architecture/call-control.md`](../architecture/call-control.md)

---

## 一、限界上下文职责

`call-control` 是外呼系统的**会话控制面**，负责：
1. 维护外呼会话与话术领域规则（默认值回退、长度不变量校验、全局唯一会话/主叫标识生成）。
2. 协调 LiveKit Server 创建媒体房间、写入 Room Metadata 并签发主叫入房 JWT。
3. 持久化通话会话基础记录。

---

## 二、领域模型与核心业务规则

### 1. 会话与身份标识（`CallSession` & `SnowflakeIdGenerator`）
- 每次发起通话生成一个十进制雪花 ID（支持通过 `CALL_CONTROL_WORKER_ID` 配置 `0..1023` 节点号）。
- 同一会话的房间号 `call-<雪花 ID>` 与主叫身份 `caller-<雪花 ID>` 共享该标识（对齐 [`contracts.md`](./contracts.md) 第二节）。

### 2. 通话话术值对象（`CallScript`）
- **空值回退**：`systemPrompt` 或 `greeting` 为 `null` 或纯空白字符串时，自动回退为领域层内置默认提示词与默认开场问候语；`voice` 为 `null` 或纯空白时归一化为 `null`（对齐 [`contracts.md`](./contracts.md) 第一节）。
- **长度不变量**：
  - `systemPrompt`：UTF-8 编码字节数 $\le 65,535$（匹配 MySQL `TEXT` 上限）。
  - `greeting`：Unicode 码点数 $\le 500$（匹配 `VARCHAR(500)`）。
  - `voice`：非空时 Unicode 码点数 $\le 128$（匹配 `VARCHAR(128)`）。
- 违反上述不变量或传入非字符串 JSON 字段时，拒绝创建房间并返回 `400 Bad Request`（`ProblemDetail`）。

### 3. 外部副作用顺序不变量
- 必须**先在 LiveKit 成功创建房间并写入 Metadata，再写入 MySQL `call_record`**。若 LiveKit 不可用，返回 `502 Bad Gateway` 且数据库不产生脏记录。

---

## 三、数据库表结构（Flyway 演进现态）

由 `src/main/resources/db/migration/` 下的 `V1`、`V2` 脚本自动维护：

```sql
CREATE TABLE IF NOT EXISTS call_record (
    id            BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    room_name     VARCHAR(64)  NOT NULL UNIQUE,
    system_prompt TEXT         NOT NULL,
    greeting      VARCHAR(500) NOT NULL,
    voice         VARCHAR(128) NULL,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) DEFAULT CHARACTER SET utf8mb4;
```

---

## 四、分层纯净度约束与测试基线

- **领域层红线**：`callcontrol.domain` 包仅允许使用 JDK 标准库，**严禁**引入 Spring、Jackson、MyBatis-Plus 或 LiveKit SDK。
- **自动化验证**：在仓库根目录执行 `mvn -f apps/call-control/pom.xml test`（需 JDK 17），覆盖领域值对象边界校验、雪花 ID 生成、应用层用例编排（含 LiveKit 失败不落库）及控制器契约切片测试。
