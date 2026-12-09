# 通话控制服务（`call-control`）DDD 架构设计

> **文档性质**：核心控制域现态架构文档（Living Architecture）。业务规约与数据模型见 [`../specs/call-control.md`](../specs/call-control.md)，对外接口契约见 [`../specs/contracts.md`](../specs/contracts.md)。

---

## 一、DDD 四层组件结构与依赖方向

`apps/call-control` 根包名为 `callcontrol`，严格遵循单向依赖与依赖倒置（DIP），确保 `domain` 层零框架与外部 SDK 耦合：

```mermaid
flowchart TD
    subgraph interfaces["interfaces 层 (HTTP 接入与错误转换)"]
        Ctrl["CallController<br/>POST /api/calls/start + ProblemDetail 异常处理"]
        Cors["WebCorsConfig"]
    end

    subgraph application["application 层 (用例编排与端口定义)"]
        UC["StartCallService"]
        MediaPort["<<interface>><br/>MediaRoomPort"]
        RepoPort["<<interface>><br/>CallRecordRepository"]
    end

    subgraph domain["domain 层 (纯 Java 领域核心)"]
        Session["CallSession"]
        Script["CallScript<br/>(默认值回退 & 字节/码点长度不变量)"]
        IdGen["SnowflakeIdGenerator<br/>(call-xxx / caller-xxx 标识生成)"]
    end

    subgraph infrastructure["infrastructure 层 (外部技术适配)"]
        LKAdapter["LiveKitMediaRoomAdapter<br/>(RoomServiceClient + AccessToken)"]
        MPAdapter["MyBatisCallRecordRepository<br/>(CallRecordPO + CallRecordMapper)"]
        Props["LiveKitProperties"]
    end

    Ctrl --> UC
    UC --> Session
    UC --> Script
    UC --> IdGen
    UC --> MediaPort
    UC --> RepoPort
    LKAdapter -.->|实现| MediaPort
    MPAdapter -.->|实现| RepoPort
    LKAdapter --> Props
```

---

## 二、发起通话一致性时序

> **外部副作用顺序决策**：先调用 LiveKit 创建房间并写入 Metadata，成功后再执行 MySQL `INSERT INTO call_record`。当本地 LiveKit 未启动或网络异常时，用例直接抛出 `MediaRoomPort.Unavailable` 并转换返回 `502 Bad Gateway`，避免在数据库中残留无效房间脏记录。

```mermaid
sequenceDiagram
    autonumber
    participant Client as 调用方 (dialer-console / HTTP Client)
    participant Ctrl as interfaces: CallController
    participant UC as application: StartCallService
    participant Dom as domain: CallSession / CallScript / SnowflakeIdGenerator
    participant LK as infrastructure: LiveKitMediaRoomAdapter
    participant DB as infrastructure: MyBatisCallRecordRepository

    Client->>Ctrl: POST /api/calls/start (可选 JSON Body)
    Ctrl->>Ctrl: 校验 JSON 字段必须为 string 或 null
    Ctrl->>UC: start(systemPrompt, greeting, voice)
    UC->>Dom: 生成雪花 ID -> roomName(call-id) & callerIdentity(caller-id)
    UC->>Dom: 构造 CallScript（空值回退 + 长度校验）
    UC->>LK: createRoomAndIssueToken(roomName, callerIdentity, script)
    LK->>LK: 序列化 Metadata JSON -> RoomServiceClient.createRoom().execute()
    LK->>LK: AccessToken 签发主叫 JWT
    LK-->>UC: 返回 {token, livekitWsUrl}
    UC->>DB: save(CallSession) -> INSERT INTO call_record
    UC-->>Ctrl: 返回 StartedCall
    Ctrl-->>Client: 200 OK (Cache-Control: no-store)
```

---

## 三、工程目录与关键依赖基线

### 1. 代码目录结构

```text
apps/call-control/
├── pom.xml
├── README.md
└── src/
    ├── main/
    │   ├── java/callcontrol/
    │   │   ├── CallControlApplication.java
    │   │   ├── interfaces/        # CallController、WebCorsConfig
    │   │   ├── application/       # StartCallService、MediaRoomPort、CallRecordRepository
    │   │   ├── domain/            # CallSession、CallScript、SnowflakeIdGenerator（纯 Java）
    │   │   └── infrastructure/    # LiveKit 适配器与配置、MyBatis-Plus PO/Mapper/仓储实现
    │   └── resources/
    │       ├── application.yml
    │       └── db/migration/
    │           ├── V1__init_call_record.sql
    │           └── V2__add_voice_to_call_record.sql
    └── test/
        └── java/callcontrol/      # domain / application / interfaces 分层测试
```

### 2. 核心技术依赖（Java 17 基线）

| 依赖组件 | 版本基线 | 架构用途 |
|---|---|---|
| `spring-boot-starter-parent` / `starter-web` | `3.3.x` | REST 控制面容器（默认端口 `8080`）与 RFC 7807 `ProblemDetail` 支持 |
| `io.livekit:livekit-server` | `0.8.x` | 服务端房间管理（`RoomServiceClient`）与 JWT 签发（`AccessToken`） |
| `mybatis-plus-spring-boot3-starter` + `mysql-connector-j` | `3.5.x` | `infrastructure` 层持久化适配（兼容 Spring Boot 3 / MySQL 8.4） |
| `flyway-core` + `flyway-mysql` | Spring Boot BOM | 应用启动自动执行 `db/migration` 下的 SQL 演进脚本 |

---

## 四、关键技术细节与维护要点

1. **区分 LiveKit 管理端 `http://` 与客户端 `ws://` 地址**
   - `RoomServiceClient.createClient(host, key, secret)` 底层基于 Retrofit/OkHttp，`host` 必须传入 `http://`（如 `LIVEKIT_API_URL=http://127.0.0.1:7880`），传 `ws://` 会抛 `IllegalArgumentException`。
   - 返回给前端的 `livekitUrl` 则读取 `LIVEKIT_WS_URL=ws://127.0.0.1:7880`。
2. **`RoomServiceClient.createRoom` 的 Kotlin 重载参数位**
   - Java 调用 `roomServiceClient.createRoom(roomName, null, null, null, metadataJson).execute()` 时，`metadata` 位于第 5 个参数，且必须显式检查 `response.isSuccessful()`。
3. **多实例雪花节点配置**
   - `SnowflakeIdGenerator` 通过 `CALL_CONTROL_WORKER_ID`（默认 `0`，有效范围 `0..1023`）区分实例，多实例共享数据库或 LiveKit 时需分配不同编号。
4. **MySQL 8.4 本地连接参数**
   - 容器 MySQL `8.4` 默认启用 `caching_sha2_password` 且本地未开 TLS，JDBC URL 需保留 `allowPublicKeyRetrieval=true&useSSL=false`。
5. **Windows 本机多 JDK 环境注意**
   - 构建与运行需使用 `JDK 17`（Makefile 已内置 `CALL_CONTROL_JAVA_HOME` 变量，手动执行 `mvn` 时需确保当前会话 `JAVA_HOME` 指向 JDK 17）。
