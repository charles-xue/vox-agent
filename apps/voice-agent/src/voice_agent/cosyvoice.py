"""百炼 CosyVoice 双向流。复用 LiveKit 阿里云插件的鉴权、连接池与 PCM 配置。"""

from __future__ import annotations

import asyncio
from contextlib import suppress
import logging
import re
import uuid

import aiohttp
from livekit.agents import APIConnectOptions, APIStatusError, DEFAULT_API_CONNECT_OPTIONS, tts
from livekit.agents.voice.io import TimedString
from livekit.plugins import aliyun

from voice_agent.playback import SynthesisSegment

logger = logging.getLogger(__name__)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class CosyVoiceSegment(SynthesisSegment):
    """一次合成任务共享一个播放时间轴。音频帧发出后，服务端仍可能修订字的结束时间。"""

    def __init__(self) -> None:
        super().__init__("")
        self._sentence = 0
        self._original = ""
        self._text_offset = 0
        self._sentence_start = 0.0
        self._words: dict[int, dict] = {}
        self._previous_ends = 0

    def update(self, output: dict, pcm_seconds: float) -> list[TimedString]:
        """原地修订回滚位置。LiveKit 的追加式时间戳通道只接收句末定稿。"""
        sentence = output.get("sentence")
        if not isinstance(sentence, dict) or sentence.get("index") != self._sentence:
            return []
        original = output.get("original_text")
        if isinstance(original, str) and original:
            self._original = original

        # 同一句的 begin、synthesis、end 事件可能重复、补充或修订同一批字。
        words = sentence.get("words")
        if isinstance(words, list):
            for word in words:
                if isinstance(word, dict) and type(word.get("begin_index")) is int:
                    self._words[word["begin_index"]] = word
        finished = output.get("type") == "sentence-end"
        if not words and not finished:
            return []

        del self._word_ends[self._previous_ends:]
        remaining = self.text[self._text_offset:]
        body = self._original.strip()
        if not body or not remaining.lstrip().startswith(body):
            if finished:
                logger.warning("[TTS] CosyVoice 句子与输入不匹配，停止推进回滚位置")
            return []
        start = self._text_offset + len(remaining) - len(remaining.lstrip())
        aligned = self._match_words(body, start, pcm_seconds if finished else None)
        if not finished or pcm_seconds <= self._sentence_start:
            return []

        # 服务端的句界在最后一个 PCM 包之后。即使数字被扩读或没有时间戳，
        # 播完本句也能按原文提交，并从下一句恢复字级对齐。
        logger.info(
            "[TTS] CosyVoice sentence=%d aligned_words=%d end_ms=%.1f",
            self._sentence, len(aligned), pcm_seconds * 1000,
        )
        self._text_offset = start + len(body)
        self._word_ends.append((pcm_seconds, self._text_offset))
        self._previous_ends = len(self._word_ends)
        self._sentence_start = pcm_seconds
        self._sentence += 1
        self._original = ""
        self._words.clear()
        return aligned

    def _match_words(self, body: str, start: int, limit: float | None) -> list[TimedString]:
        cursor = 0
        previous_end = self._sentence_start
        next_index = None
        aligned = []
        # 逐位朗读的金额不能在数字或小数点中间截断。
        partial_numbers = {
            i for number in _NUMBER.finditer(body) for i in range(number.start() + 1, number.end())
        }
        for index, word in sorted(self._words.items()):
            token = word.get("text")
            end_index = word.get("end_index")
            begin, end = word.get("begin_time"), word.get("end_time")
            # 索引可能指向扩读文本，不能直接用来切原文。时间是任务累计毫秒。
            if (
                index < 0 or (next_index is not None and index != next_index)
                or type(end_index) is not int or end_index <= index
                or not isinstance(token, str) or not token
                or type(begin) is not int or type(end) is not int
                or not 0 <= begin < end <= 2**31 - 1
                or begin / 1000 < previous_end
                or (limit is not None and end / 1000 > limit)
            ):
                break
            if not token.isspace():
                while cursor < len(body) and body[cursor].isspace():
                    cursor += 1
            if not body.startswith(token, cursor):
                break
            cursor += len(token)
            next_index = end_index
            previous_end = end / 1000
            if limit is not None:
                aligned.append(TimedString(text=token, start_time=begin / 1000, end_time=previous_end))
            if cursor not in partial_numbers:
                self._word_ends.append((previous_end, start + cursor))
        return aligned


class CosyVoiceTTS(aliyun.TTS):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.capabilities.aligned_transcript = True

    @property
    def model(self) -> str:
        return self._opts.model

    @property
    def provider(self) -> str:
        return "dashscope"

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> CosyVoiceStream:
        return CosyVoiceStream(self, conn_options)

    async def aclose(self) -> None:
        await self._pool.aclose()


class CosyVoiceStream(tts.SynthesizeStream):
    def __init__(self, engine: CosyVoiceTTS, conn_options: APIConnectOptions) -> None:
        self._engine = engine
        self.segment: CosyVoiceSegment
        super().__init__(tts=engine, conn_options=conn_options)

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        opts = self._engine._opts
        task_id = uuid.uuid4().hex
        request = opts.get_run_task_params(task_id)
        if self._engine.capabilities.aligned_transcript:
            request["payload"]["parameters"]["word_timestamp_enabled"] = True
        self.segment = CosyVoiceSegment()  # SDK 仅在没有输出音频时重试，重放输入。
        output_emitter.initialize(
            request_id=task_id, sample_rate=opts.sample_rate, mime_type="audio/pcm",
            num_channels=1, stream=True, frame_size_ms=20,
        )
        output_emitter.start_segment(segment_id=task_id)
        timeout = self._conn_options.timeout
        started = asyncio.Event()

        async def send(ws: aiohttp.ClientWebSocketResponse) -> None:
            await started.wait()
            async for chunk in self._input_ch:
                if isinstance(chunk, str) and chunk:
                    self._mark_started()
                    self.segment.text += chunk
                    await ws.send_json(opts.get_continue_task_params(chunk, task_id))
            await ws.send_json(opts.get_finish_task_params(task_id))

        async def receive(ws: aiohttp.ClientWebSocketResponse) -> None:
            pcm_bytes = 0
            while True:
                msg = await ws.receive(timeout=timeout)
                if msg.type == aiohttp.WSMsgType.BINARY:
                    if not started.is_set():
                        raise APIStatusError("CosyVoice audio before task-started")
                    pcm_bytes += len(msg.data)
                    output_emitter.push(msg.data)
                    continue
                if msg.type != aiohttp.WSMsgType.TEXT:
                    raise APIStatusError("CosyVoice connection closed before task-finished")
                data = msg.json()
                header = data.get("header", {})
                if header.get("task_id") != task_id:
                    raise APIStatusError("CosyVoice task mismatch")
                event = header.get("event")
                if event == "task-started":
                    started.set()
                elif event == "result-generated":
                    output = data.get("payload", {}).get("output")
                    if isinstance(output, dict):
                        aligned = self.segment.update(output, pcm_bytes / (2 * opts.sample_rate))
                        if aligned:
                            output_emitter.push_timed_transcript(aligned)
                elif event == "task-finished":
                    if not started.is_set() or not self._input_ended:
                        raise APIStatusError("CosyVoice task finished prematurely")
                    return
                elif event == "task-failed":
                    code = header.get("error_code", "unknown")
                    message = str(header.get("error_message", "")).lower()
                    if self._engine.capabilities.aligned_transcript and not pcm_bytes and (
                        "timestamp" in message or "时间戳" in message
                    ):
                        self._engine.capabilities.aligned_transcript = False
                        logger.warning("[TTS] CosyVoice 音色拒绝时间戳，回退到句级对齐")
                    raise APIStatusError(f"CosyVoice task failed: {code}", request_id=task_id)

        try:
            async with self._engine._pool.connection(timeout=timeout) as ws:
                await ws.send_json(request)
                sender = asyncio.create_task(send(ws))
                receiver = asyncio.create_task(receive(ws))
                try:
                    await asyncio.gather(sender, receiver)
                except asyncio.CancelledError:
                    # 不等远端确认。退出时连接池淘汰此连接，避免旧任务污染下一轮。
                    cancel = opts.get_finish_task_params(task_id)
                    cancel["payload"]["input"]["directive"] = "cancel"
                    with suppress(TimeoutError, aiohttp.ClientError, ConnectionError):
                        await asyncio.wait_for(ws.send_json(cancel), timeout=0.01)
                    raise
                finally:
                    sender.cancel()
                    receiver.cancel()
                    await asyncio.gather(sender, receiver, return_exceptions=True)
        except (aiohttp.ClientError, TimeoutError, ConnectionError) as exc:
            raise APIStatusError("CosyVoice connection failed") from exc
        output_emitter.end_segment()
