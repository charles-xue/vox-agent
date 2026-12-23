# 语音代理内部架构

[模块规约](../specs/voice-agent.md)定义可观察行为，[ADR-002](../adr/002-voice-agent-ports.md)记录分层取舍。

## 源码依赖

```text
main → bootstrap ─┬→ interfaces/livekit → domain
                  ├→ application → domain
                  └→ infrastructure → domain
```

图中箭头表示当前跨包导入。允许的依赖范围见[模块规约](../specs/voice-agent.md#二模块内部结构)。应用层用 Python `Protocol` 描述端口。具体实现遵守约定的方法签名，无需导入或继承端口。运行时，`bootstrap` 连接用例与实现，两个外围包彼此独立。

| 用例或回调 | 应用端口 | 实现位置 |
|---|---|---|
| [启动会话](../../apps/voice-agent/src/voice_agent/application/session/start_session.py) | [Session](../../apps/voice-agent/src/voice_agent/application/ports/session.py) | [LiveKitSession](../../apps/voice-agent/src/voice_agent/infrastructure/livekit/session.py) |
| [按段合成](../../apps/voice-agent/src/voice_agent/application/speech/synthesis.py) | [SegmentSynthesizer](../../apps/voice-agent/src/voice_agent/application/ports/synthesis.py) | [SegmentedTTS](../../apps/voice-agent/src/voice_agent/infrastructure/tts/segmented.py) |
| [双向收发](../../apps/voice-agent/src/voice_agent/application/speech/synthesis.py) | [DuplexStream](../../apps/voice-agent/src/voice_agent/application/ports/synthesis.py) | [CosyVoiceStream](../../apps/voice-agent/src/voice_agent/infrastructure/tts/cosyvoice/stream.py) |

[Worker 装配](../../apps/voice-agent/src/voice_agent/bootstrap/worker.py)向 Agent 注入[合成策略](../../apps/voice-agent/src/voice_agent/bootstrap/synthesis.py)和音频出口包装函数。若模型或音色按房间变化，按当前会话取引擎和采样率。

## 一次通话

1. Worker 预热 VAD。入房适配器读取 Metadata，解析为 `CallScript`。装配层按音色创建会话，在启动前挂载遥测。
2. `start_session` 启动会话，真实通话等待主叫就绪，控制台跳过等待。非空开场白与后续回复共用可打断的播报路径。
3. Agent 回调交给注入的合成策略。分段路径先按标点切分，再逐段过滤、合成和关闭。双向路径先清理格式，按限时数字缓冲产生片段，收到可读内容后才开启一条流。发送任务与音频读取并行，正常结束关闭一次输入，取消时回收发送任务与未完成的读取。
4. 供应商适配器将句子修订转换成领域时间轴，音频适配器按需重采样并标记片段引用。播放结束时按已接收的音频时长限制可提交范围。LiveKit 通过同一次播放完成事件写入历史。

## 双向合成的数字读法与原文回滚设计

模型可能先输出 `报价3`，再输出 `59` 和 `9元`。按块直接发送时，合成端收到第一块时还不知道数字的用途。即使一次发完，若字词事件返回“三”而输入是 `3`，逐字比较也可能在该处停止。发送端要能确定数字的用途，接收端要能把实际朗读位置还原到原文。具体读法和等待上限见[流式数字识别与回滚](../specs/voice-agent.md#流式数字识别与回滚)。

### 发送顺序与取消

[双向合成用例](../../apps/voice-agent/src/voice_agent/application/speech/synthesis.py)对开场白和回复采用相同的处理顺序。先清理格式，再识别数字，最后按标点发送。跨块检查 Markdown 行首，避免把 `2026` 之后的 `-12` 当作列表。每轮的[数字识别器](../../apps/voice-agent/src/voice_agent/domain/speech/numbers.py)独立保存候选、左侧最多 16 个字符的提示词上下文与计时信息。[number_batches](../../apps/voice-agent/src/voice_agent/application/speech/number_batches.py) 负责异步读取和超时唤醒，输出带类型的原文片段，供后续读法转换使用。下表将同一输入块产生的多次提交拼接展示。

| 本次输入 | 本次交给同一合成流的文本 | 留待判断 |
|---|---|---|
| `报价3` | `报价` | `3` |
| `59` | 无 | `359` |
| `9元，预计14:` | `三千五百九十九元，预计` | `14:` |
| `30到达。` | `十四点三十分到达。` | 无 |

1. **直发与收集**　从左至右扫描，稳定的普通前缀立即交给发送端。遇到数字开始收集，保留跨块的提示词和可能属于数字的分隔符。单位足以确定类型时立即结算。用来确认边界的后一个普通字符仍交给扫描器处理一次。连续普通文字可合并提交。
2. **到期透传**　由一个协程串行处理上游输入和计时。用单调时钟计算总时限与空闲时限，始终只保留一个待完成的上游读取。等待到期时保留该读取，发送缓存原文，并进入透传状态。后续只跟踪这一表达式的边界，遇到边界才恢复识别。空块不延长期限，首块只有数字时也能独立唤醒。
3. **结束与取消**　正常结束结算尾部并调用一次 `end_input()`。取消或异常优先于计时和尾部提交，丢弃候选，清理未完成的读取和计时，关闭收发任务。已经进入音频出口的部分按当轮播放位置结算。迟到事件不得修改已结算的历史。

### 原文和朗读文本的映射

每轮保留两份文本。原文是格式清理后、数字转换前的可播文本，朗读文本是交给 TTS 的内容。[pronunciation.py](../../apps/voice-agent/src/voice_agent/domain/speech/pronunciation.py) 按识别类型生成中文读法，`SpeechScript` 按朗读文本的 Unicode 码点位置记录可提交的原文长度。普通文字逐字递增，转换后的表达式读完前保持在其原文起点，最后一字结束才推进到原文末尾。下表用左闭右开区间展示对应关系。

| 原文 | 原文区间 | 朗读文本 | 朗读区间 | 可提交位置 |
|---|---|---|---|---|
| `报价` | [0, 2) | 报价 | [0, 2) | 可信字词末尾 |
| `3599元` | [2, 7) | 三千五百九十九元 | [2, 10) | 读完“元”后到原文下标 7 |
| `，预计` | [7, 10) | ，预计 | [10, 13) | 逗号随下一字词 |
| `14:30` | [10, 15) | 十四点三十分 | [13, 19) | 读完“分”后到原文下标 15 |
| `到达。` | [15, 18) | 到达。 | [19, 22) | 字词末尾及整句结束 |

发送前登记映射，向 SDK 的 `push_text` 只传朗读字符串。[stream.py](../../apps/voice-agent/src/voice_agent/infrastructure/tts/cosyvoice/stream.py) 按本次实际发送进度取对应原文，避免把尚在排队的文本计入已发范围。首帧前 SDK 重试可重放相同输入，复用映射，重置该次连接的发送位置、句序和时间轴。首帧后不重播。

[原文边界与对齐](../../apps/voice-agent/src/voice_agent/domain/speech/alignment.py)按本轮原文识别透传数字和原生中文金额、时间。输入未结束时，对仍可延长的尾部数词保留其起点。字词和句末时间戳保留对应的原文位置，在读取历史时按最新的数词边界回退。这样即使服务端把同一价格拆到两句中，第一句的结束时间也不能放行半个价格。

### 从时间戳恢复原文

1. **按句对齐**　[供应商适配器](../../apps/voice-agent/src/voice_agent/infrastructure/tts/cosyvoice/events.py)解析事件，[领域时间轴](../../apps/voice-agent/src/voice_agent/domain/speech/timeline.py)按句序处理并按字词起点去重。修订时重算当前句的候选结束位置。用服务端 `original_text` 核对已发送的朗读范围，再匹配字词。允许标点留空、空白差异及已登记表达式的确定等价读法。词被拆分时累积匹配，单词横跨多个区间时共用该词的结束时间，禁止按字符数估算时间。
2. **处理缺口**　句序和已确认文本位置分别维护。对不明替换、漏词、时间倒序或有多个匹配位置的片段，冻结连续前缀，继续接收后续事件。只有修订补齐缺口，或句末事件能确定从上次边界起的完整文本范围及累计 PCM 结束时间，才能恢复推进。跨句的受保护表达式还需等到整个表达式完成。禁止搜索后文中相似的词直接跳过缺口。
3. **按播放位置截断**　[音频出口](../../apps/voice-agent/src/voice_agent/infrastructure/livekit/audio_output.py)记录各片段的起点和已接收时长。[对话回滚规则](../../apps/voice-agent/src/voice_agent/domain/conversation/rollback.py)限制播放位置，扣除片段起点后，由[片段播放规则](../../apps/voice-agent/src/voice_agent/domain/speech/playback.py)返回该段可确认的原文。音频出口把合并后的前缀通过 `synchronized_transcript` 交给 LiveKit 一次提交。向 SDK 输出的定稿字词也映射回原文，保持字幕契约不变。

### 验证与定位

- **读法与对齐**　在同一音色和语速下对照拆块原文、整块原文和归一化朗读文本。分别检查实际声音、字词事件和后续普通文本的回滚结果，区分输入分块、合成读法和时间戳匹配的影响。
- **播放偏差**　用固定话术对照浏览器实际听到的末字、Worker 播放位置、写入历史的末字、下一轮模型输入以及口头复述。先区分播放缓冲、截断和复述偏差。标点单列，避免统一减去固定字数。
- **延迟**　普通文字开头和纯数字开头分别比较改动前后的首音延迟与插话停播耗时，记录中位数和第 95 百分位，沿用[系统概览](./system-overview.md)第三节的响应与打断预算。新增诊断日志只记录轮次、类型、区间、等待时长、结算原因和播放时长，避免记录号码与原文。

## 扩展与验证

新增普通 TTS 可复用分段适配器。双向引擎需接收带类型的原文片段，提供结束输入、音频读取和取消能力。供应商协议在 `infrastructure/tts` 转换，选择逻辑放在 `bootstrap`。每次播报独立持有缓冲、时间轴和任务，首帧前重试须复用原文映射并重建时间轴。

运行 [pytest](../specs/voice-agent.md#四测试与验证基线) 检查依赖方向、无 SDK 核心用例和真实 SDK 搭配模拟传输的集成行为。
