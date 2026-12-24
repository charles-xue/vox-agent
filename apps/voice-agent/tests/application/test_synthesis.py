"""用内存端口验证合成顺序、取消传播和资源所有权。"""

import asyncio
from contextlib import aclosing, asynccontextmanager

import pytest

from voice_agent.application.speech.synthesis import synthesize_duplex, synthesize_segments
from voice_agent.domain.speech.numbers import SpeechPart


async def chunks(*values):
    for value in values:
        yield value


class Stream:
    def __init__(self):
        self.sent = []
        self.finished = asyncio.Event()
        self.closed = False
        self.ends = 0

    @asynccontextmanager
    async def open(self):
        try:
            yield self
        finally:
            await self.aclose()

    def push_parts(self, parts):
        self.sent.append(parts)

    def end_input(self):
        self.ends += 1
        self.finished.set()

    async def frames(self, sample_rate):
        yield sample_rate
        await self.finished.wait()

    async def aclose(self):
        self.closed = True
        self.finished.set()


async def test_duplex_preserves_numbers_and_closes_input_once():
    stream = Stream()
    text = chunks("报价1,", "299元，明天送达。")
    async with asyncio.timeout(2):
        assert [f async for f in synthesize_duplex(text, stream.open, 24000)] == [24000]
    assert stream.sent == [
        [SpeechPart("报价")],
        [SpeechPart("1,299元", "money"), SpeechPart("，")],
        [SpeechPart("明天送达。")],
    ]
    assert stream.ends == 1 and stream.closed


async def test_consumer_stop_cancels_pending_input_without_flushing_it():
    reading = asyncio.Event()
    cancelled = asyncio.Event()

    async def source():
        try:
            yield "报价35"
            reading.set()
            await asyncio.Future()
        finally:
            cancelled.set()

    stream = Stream()
    async with asyncio.timeout(2):
        async with aclosing(synthesize_duplex(source(), stream.open, 16000)) as frames:
            assert await anext(frames) == 16000
            await reading.wait()
    assert cancelled.is_set() and stream.closed
    assert stream.ends == 0 and stream.sent == [[SpeechPart("报价")]]


async def test_input_failure_unblocks_receiver_and_propagates():
    async def source():
        yield "你好"
        raise ValueError("source failed")

    stream = Stream()
    async with asyncio.timeout(2):
        with pytest.raises(ValueError, match="source failed"):
            async for _ in synthesize_duplex(source(), stream.open, None):
                pass
    assert stream.closed and stream.ends == 0


async def test_segments_are_closed_before_opening_the_next():
    events = []

    class Synthesizer:
        async def synthesize_segment(self, text):
            events.append(text)
            try:
                yield text
            finally:
                events.append("closed")

    frames = synthesize_segments(chunks("共1,", "299元，收到。"), Synthesizer())
    assert [f async for f in frames] == ["共1,299元，", "收到。"]
    assert events == ["共1,299元，", "closed", "收到。", "closed"]
