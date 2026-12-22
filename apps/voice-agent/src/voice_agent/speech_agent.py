"""向双向合成流持续发送文本，其他引擎按标点逐段合成。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import aclosing
import re

from livekit import agents, rtc
from livekit.agents import tts
from livekit.agents.types import TimedString, USERDATA_TIMED_TRANSCRIPT, USERDATA_TTS_STARTED_TIME
from livekit.agents.voice.transcription.filters import filter_markdown

from voice_agent.cosyvoice import CosyVoiceStream, CosyVoiceTTS
from voice_agent.playback import PLAYBACK_SEGMENT, PlaybackAudioOutput, SynthesisSegment


_PUNCTUATION = "，。！？；、,.!?;"
# 查看数字后逗号或句点的下一个字符，以保留 1,000 或 3.14 等数字。
_BOUNDARY = re.compile(r"[，。！？；、!?;]|(?<!\d)[,.]|[,.](?=\D)")


async def _speech_segments(text: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    pending = ""
    async for chunk in text:
        scan_from = max(0, len(pending) - 1)
        pending += chunk
        start = 0
        for boundary in _BOUNDARY.finditer(pending, scan_from):
            segment = pending[start : boundary.end()]
            start = boundary.end()
            if segment.strip().rstrip(_PUNCTUATION).strip():
                yield segment
        pending = pending[start:]

    if pending.strip().rstrip(_PUNCTUATION).strip():
        yield pending


async def _segment_chunks(segment: str) -> AsyncGenerator[str, None]:
    yield segment


async def _duplex_chunks(text: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    # SDK 的 Markdown 过滤器会等待分隔符。纯文本直接发，遇到标记后再交给跨块过滤器。
    chunks = aiter(text)
    async for chunk in chunks:
        if re.search(r"[*_`~\[#>]|^\s*[-+]|!\[", chunk):
            async def marked_text() -> AsyncGenerator[str, None]:
                yield chunk
                async for rest in chunks:
                    yield rest

            async for filtered in filter_markdown(marked_text()):
                yield filtered
            return
        yield chunk


def _push_duplex_text(stream: CosyVoiceStream, chunk: str) -> None:
    # 块内按标点提交，末尾未成句的文本也立即发出，保持同一双向任务。
    start = 0
    for boundary in _BOUNDARY.finditer(chunk):
        if boundary.start() == start:
            continue
        stream.push_text(chunk[start : boundary.end()])
        start = boundary.end()
    if start < len(chunk):
        stream.push_text(chunk[start:])


class SpeechAgent(agents.Agent):
    """按引擎能力选择双向流式合成或按标点逐段合成。"""

    async def on_enter(self) -> None:
        output = self.session.output.audio
        if output is not None and not isinstance(output, PlaybackAudioOutput):
            self.session.output.audio = PlaybackAudioOutput(output)

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: agents.ModelSettings
    ) -> AsyncGenerator[rtc.AudioFrame, None]:
        engine = self.session.tts
        if engine is None:
            raise RuntimeError("SpeechAgent requires a TTS engine")

        output = self.session.output.audio
        sample_rate = output.sample_rate if output is not None else None
        conn_options = self.session.conn_options.tts_conn_options
        if isinstance(engine, CosyVoiceTTS):
            async with aclosing(self._duplex_audio(engine, text, sample_rate)) as frames:
                async for frame in frames:
                    yield frame
            return

        adapter = None
        if not engine.capabilities.streaming:
            adapter = tts.StreamAdapter(tts=engine)
            engine = adapter

        try:
            async with aclosing(_speech_segments(text)) as segments:
                async for segment in segments:
                    spoken_text = "".join(
                        [chunk async for chunk in filter_markdown(_segment_chunks(segment))]
                    )
                    if not spoken_text.strip().rstrip(_PUNCTUATION).strip():
                        continue
                    async with engine.stream(conn_options=conn_options) as stream:
                        stream.push_text(spoken_text)
                        stream.end_input()
                        playback = SynthesisSegment(spoken_text)
                        async for frame in _audio_frames(stream, sample_rate, playback):
                            yield frame
        finally:
            if adapter is not None:
                await adapter.aclose()

    async def _duplex_audio(
        self, engine: CosyVoiceTTS, text: AsyncIterable[str], sample_rate: int | None
    ) -> AsyncGenerator[rtc.AudioFrame, None]:
        async with aclosing(_duplex_chunks(text)) as chunks:
            async for first in chunks:
                if first.strip().rstrip(_PUNCTUATION).strip():
                    break
            else:
                return

            async def feed(stream: CosyVoiceStream) -> None:
                try:
                    async for chunk in chunks:
                        _push_duplex_text(stream, chunk)
                except Exception:
                    # 上游失败时同时终止收音频的迭代。取消由外层上下文处理。
                    await stream.aclose()
                    raise
                stream.end_input()

            conn_options = self.session.conn_options.tts_conn_options
            async with engine.stream(conn_options=conn_options) as stream:
                _push_duplex_text(stream, first)
                feeder = asyncio.create_task(feed(stream))
                try:
                    async for frame in _audio_frames(stream, sample_rate):
                        yield frame
                    await feeder
                finally:
                    feeder.cancel()
                    await asyncio.gather(feeder, return_exceptions=True)


async def _audio_frames(
    stream: tts.SynthesizeStream, sample_rate: int | None, segment: SynthesisSegment | None = None
) -> AsyncGenerator[rtc.AudioFrame, None]:
    resampler = None
    first_provider_segment = None
    synthesis_start = None
    pending_words: list[TimedString] = []

    def tag(frame: rtc.AudioFrame) -> rtc.AudioFrame:
        assert segment is not None
        if synthesis_start is not None:
            frame.userdata[USERDATA_TTS_STARTED_TIME] = synthesis_start
        if pending_words:
            frame.userdata[USERDATA_TIMED_TRANSCRIPT] = pending_words.copy()
            pending_words.clear()
        frame.userdata[PLAYBACK_SEGMENT] = segment
        segment.audio_duration += frame.duration
        return frame

    async for audio in stream:
        frame = audio.frame
        if first_provider_segment is None:
            first_provider_segment = audio.segment_id
            if sample_rate is not None and frame.sample_rate != sample_rate:
                # SDK 重采样会丢失帧上的段标记，先在此处完成重采样。
                resampler = rtc.AudioResampler(
                    frame.sample_rate, sample_rate, num_channels=frame.num_channels
                )
        words = frame.userdata.get(USERDATA_TIMED_TRANSCRIPT, ())
        if isinstance(stream, CosyVoiceStream):
            # 服务端事件可在对应帧送出后修订时间戳，播放出口持有同一个对象。
            segment = stream.segment
        else:
            assert segment is not None
            if audio.segment_id == first_provider_segment:
                for word in words:
                    segment.add_word(word)
        synthesis_start = synthesis_start or frame.userdata.get(USERDATA_TTS_STARTED_TIME)
        if resampler is not None:
            pending_words.extend(words)
        output_frames = resampler.push(frame) if resampler is not None else (frame,)
        for output_frame in output_frames:
            yield tag(output_frame)

    if segment is None:
        return
    if resampler is not None:
        for frame in resampler.flush():
            yield tag(frame)
    segment.complete = True
