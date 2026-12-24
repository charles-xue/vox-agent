"""单轮合成。发送端和接收端共享生命周期，取消不会提交未完成的尾部。"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable, Callable
from contextlib import AbstractAsyncContextManager, aclosing
from typing import TypeVar

from voice_agent.application.ports.synthesis import DuplexStream, SegmentSynthesizer
from voice_agent.application.speech.number_batches import number_batches
from voice_agent.domain.speech.numbers import SpeechPart
from voice_agent.domain.speech.segmentation import has_speech, phrases, speech_segments

Frame = TypeVar("Frame")


async def synthesize_segments(
    text: AsyncIterable[str], synthesizer: SegmentSynthesizer[Frame],
) -> AsyncGenerator[Frame, None]:
    async with aclosing(speech_segments(text)) as segments:
        async for segment in segments:
            async with aclosing(synthesizer.synthesize_segment(segment)) as frames:
                async for frame in frames:
                    yield frame


def _send(stream: DuplexStream[Frame], batch: list[SpeechPart]) -> None:
    for phrase in phrases(batch):
        stream.push_parts(phrase)


async def synthesize_duplex(
    text: AsyncIterable[str],
    open_stream: Callable[[], AbstractAsyncContextManager[DuplexStream[Frame]]],
    sample_rate: int | None,
) -> AsyncGenerator[Frame, None]:
    async with aclosing(number_batches(text)) as batches:
        async for first in batches:
            if any(has_speech(part.text) for part in first):
                break
        else:
            return

        async def feed(stream: DuplexStream[Frame]) -> None:
            try:
                async for batch in batches:
                    _send(stream, batch)
                stream.end_input()
            except Exception:
                # 上游失败时唤醒正在等待音频的接收端。
                await stream.aclose()
                raise

        async with open_stream() as stream:
            _send(stream, first)
            feeder = asyncio.create_task(feed(stream))
            try:
                async with aclosing(stream.frames(sample_rate)) as frames:
                    async for frame in frames:
                        yield frame
                await feeder
            finally:
                feeder.cancel()
                await asyncio.gather(feeder, return_exceptions=True)
