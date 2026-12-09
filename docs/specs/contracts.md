# 跨模块核心契约（`contracts`）

> **单一真值声明（SSOT）**：本文件定义 `dialer-console`、`call-control` 与 `voice-agent` 之间的共享 HTTP 接口、LiveKit 房间/元数据格式及实时双向字幕协议，随里程碑迭代就地演进。任何跨端字段、校验约束或协议变更，必须先更新本文件，再同步修改关联模块。

---

## 一、HTTP 接口契约（`dialer-console` ↔ `call-control`）

### 发起外呼会话：`POST /api/calls/start`

- **默认本地地址**：`http://127.0.0.1:8080/api/calls/start`（`dialer-console` 开发态通过 Vite `/api` 代理转发）
- **请求 `Content-Type`**：`application/json`（允许空请求体或 `{}`）
- **响应 `Cache-Control`**：`no-store`（响应含房间鉴权 JWT，禁止客户端与中间层缓存）

#### 1. 请求体（可选）

所有字段均为可选字符串（传入数字、布尔值等非字符串类型将返回 `400`；缺省、`null` 或纯空白字符串按回退规则处理）：

```json
{
  "systemPrompt": "你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。",
  "greeting": "您好，我是智能语音助手，请问现在方便通话吗？",
  "voice": "longyingmu_v3"
}
```

| 字段 | JSON 类型 | 必填 | 长度上限 | 缺省 / 空白回退规则 |
|---|---|---|---|---|
| `systemPrompt` | `string` | 否 | `65,535` UTF-8 字节 | 回退为服务端内置默认系统提示词 |
| `greeting` | `string` | 否 | `500` Unicode 字符 | 回退为服务端内置默认开场问候语 |
| `voice` | `string` | 否 | `128` Unicode 字符 | 归一化为 `null`，由 `voice-agent` 使用当前供应商默认音色 |

#### 2. 成功响应（`200 OK`）

```json
{
  "roomName": "call-253950100684800000",
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "livekitUrl": "ws://127.0.0.1:7880"
}
```

| 字段 | JSON 类型 | 说明 |
|---|---|---|
| `roomName` | `string` | LiveKit 房间名称（格式为 `call-<雪花 ID>`） |
| `token` | `string` | 授予主叫方加入该房间的 LiveKit JWT 访问令牌 |
| `livekitUrl` | `string` | 前端直连 LiveKit Server 的 WebSocket 地址 |

#### 3. 错误响应（RFC 7807 `application/problem+json`）

| HTTP 状态码 | 触发场景 | `detail` 说明与调用方处理约定 |
|---|---|---|
| `400 Bad Request` | 请求字段不是合法 JSON 字符串，或超出上表长度上限 | 返回具体校验失败原因（如 `greeting must be at most 500 characters`）；前端提示修正话术或音色配置 |
| `502 Bad Gateway` | 下游 LiveKit Server 未启动、连接超时或创建房间失败 | `Could not create the media room`（此时不写入数据库脏记录）；前端提示检查 LiveKit 服务状态 |

---

## 二、LiveKit 房间、身份与 Room Metadata 契约（`call-control` ↔ `voice-agent`）

### 1. 房间命名、参与者身份与 Token 授权
- **房间名称（`roomName`）**：`call-<雪花 ID>`（如 `call-253950100684800000`）。
- **主叫方身份（`participant.identity`）**：`caller-<雪花 ID>`（与同次通话的 `roomName` 共用同一个十进制雪花标识）。
- **主叫方 Token 权限（`VideoGrants`）**：绑定目标 `roomName` 与 `caller-<雪花 ID>`，开启 `roomJoin`、`canPublish`、`canSubscribe`、`canPublishData`。

### 2. Room Metadata JSON 格式（`call-control` 写入 → `voice-agent` 读取）
`call-control` 在调用 LiveKit `CreateRoom` 时，将归一化后的话术配置序列化为扁平 JSON 字符串写入 `room.metadata`：

```json
{
  "systemPrompt": "你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。",
  "greeting": "您好，我是智能语音助手，请问现在方便通话吗？",
  "voice": "longyingmu_v3"
}
```

- **可选字段约定**：`voice` 未指定时为 `null` 或省略，此时 `voice-agent` 使用环境变量或当前供应商默认音色。
- **读取容错约定**：当 `room.metadata` 为空、非合法 JSON 或字段缺失/类型不符时，`voice-agent` 必须记录 `WARN` 日志并回退内置默认话术，**不得中断入房或崩溃退出**。

---

## 三、实时双向字幕协议契约（`voice-agent` ↔ `LiveKit` ↔ `dialer-console`）

采用 LiveKit 原生实时转录通道 **`lk.transcription`**：
1. **发送侧（`voice-agent`）**：开启会话级 Transcription 转发，自动向房间推送用户流式 ASR 识别文本与 Agent 流式播报文本。
2. **接收侧（`dialer-console`）**：订阅 `RoomEvent.TranscriptionReceived`，按 `participant.identity` 是否以 `caller-` 开头区分“主叫用户”与“AI 语音助手”，并按 `TranscriptionSegment.id` 原地刷新同一句话的流式片段（`final: true` 时定稿）。
