"""单轮双向任务的 WebSocket 收发与重试。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import suppress
import logging
import uuid

import aiohttp
from livekit import rtc
from livekit.agents import APIConnectOptions, APIStatusError, tts
from livekit.plugins import aliyun

from voice_agent.domain.speech.numbers import SpeechPart
from voice_agent.domain.speech.pronunciation import SpeechScript
from voice_agent.infrastructure.livekit.audio_frames import audio_frames
from voice_agent.infrastructure.tts.cosyvoice.events import CosyVoiceSegment

logger = logging.getLogger(__name__)


class CosyVoiceStream(tts.SynthesizeStream):
    def __init__(self, engine: aliyun.TTS, conn_options: APIConnectOptions) -> None:
        self._engine = engine
        self.segment: CosyVoiceSegment
        self._script = SpeechScript()
        super().__init__(tts=engine, conn_options=conn_options)

    def frames(self, sample_rate: int | None) -> AsyncGenerator[rtc.AudioFrame, None]:
        # 首帧前重试会替换时间轴，读取帧时再取本次连接的片段。
        return audio_frames(self, sample_rate, current_segment=lambda: self.segment)

    def push_text(self, token: str) -> None:
        self.push_parts([SpeechPart(token)])

    def push_parts(self, parts: list[SpeechPart]) -> None:
        if not self._input_ch.closed:
            super().push_text(self._script.append(parts))

    def end_input(self) -> None:
        self._script.finished = True
        super().end_input()

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        opts = self._engine._opts
        task_id = uuid.uuid4().hex
        request = opts.get_run_task_params(task_id)
        if self._engine.capabilities.aligned_transcript:
            request["payload"]["parameters"]["word_timestamp_enabled"] = True
        # SDK 仅在首帧前重放已登记的朗读文本。重建时间轴，复用原文映射。
        self.segment = CosyVoiceSegment(self._script)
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
                    self.segment.append_spoken(chunk)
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
