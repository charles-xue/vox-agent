# 拨号与字幕控制台模块规约（`dialer-console`）

- **模块路径**：[`../../apps/dialer-console/`](../../apps/dialer-console/)
- **对外契约（SSOT）**：[`./contracts.md`](./contracts.md)（第一节 HTTP 接口契约 & 第三节 实时双向字幕契约）

---

## 一、限界上下文职责

`dialer-console` 是面向测试与演示用户的**浏览器交互终端**，采用 `Vite + React + TypeScript + Mantine + livekit-client` 构建（本地默认运行于 `http://127.0.0.1:5173`，将 `/api` 代理至 `http://127.0.0.1:8080`），负责发起模拟外呼、管理本地麦克风上行、保障远端语音播放并实时渲染双向流式对话字幕。

---

## 二、通话 UI 状态机规约

```mermaid
stateDiagram-v2
    [*] --> Idle: 初始加载
    Idle --> Connecting: 点击“模拟外呼”<br/>(请求麦克风 + POST /api/calls/start + 连接 LiveKit)
    Connecting --> InCall: 入房成功且麦克风音轨就绪
    Connecting --> Idle: 连接途中主动点击“挂断”（中止请求并释放资源）
    Connecting --> Error: 接口报错 / 麦克风权限拒绝 / LiveKit 建连失败
    InCall --> InCall: 切换“静音 / 取消静音” & 原地刷新双向流式字幕
    InCall --> Ended: 点击“挂断”或远端房间关闭
    Ended --> Connecting: 点击“重新呼叫”
    Error --> Connecting: 点击“重试”
```

---

## 三、核心交互与行为不变量

1. **话术与音色可选配置**
   - 提供可展开/折叠的配置区，支持临时输入 `greeting`、`systemPrompt` 与 `voice`；留空或纯空白字段在请求时省略，交由 `call-control` 回退默认值（遵循 [`contracts.md`](./contracts.md) 第一节）。
2. **连接生命周期与麦克风彻底释放**
   - **模拟外呼**：仅在 `Idle`、`Ended`、`Error` 态可触发。
   - **静音 / 取消静音**：仅在 `InCall` 态可用，实时暂停或恢复本地麦克风音轨上行。
   - **挂断**：在 `Connecting` 与 `InCall` 态均可用；触发时必须中止未完成的 HTTP 请求、停止本地媒体 Track（立即熄灭浏览器麦克风占用指示灯）并断开 LiveKit Room 连接。
3. **实时双向流式字幕渲染**
   - 遵循 [`contracts.md`](./contracts.md) 第三节监听 `lk.transcription`。
   - 按 `participant.identity` 是否具有 `caller-` 前缀区分**主叫用户（右侧气泡）**与**AI 语音助手（左侧气泡）**。
   - 同一 `segment.id` 的流式增量在原气泡内原地刷新，新消息到来时平滑滚动到底部。
4. **浏览器自动播放策略（Autoplay Policy）保障**
   - 在用户点击“模拟外呼”交互手势上下文中调用 `room.startAudio()`；若仍被浏览器策略拦截（`canPlaybackAudio === false`），界面必须显式展示“播放远端语音”恢复入口，防止开场白被静默吞掉。
5. **明确的可读错误反馈**
   - 针对麦克风权限拒绝、`call-control` 未启动、参数超限（`400`）以及 LiveKit 建房失败（`502`），均需映射为清晰的中文提示（对齐 [`contracts.md`](./contracts.md) 第一节错误响应），严禁白屏或未捕获崩溃。

---

## 四、构建验证基线

- 在仓库根目录执行 `npm --prefix apps/dialer-console run build`，必须零 TypeScript 类型错误并成功生成生产静态产物。
