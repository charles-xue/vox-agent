"""异步数字缓冲的时限、错误与任务清理。"""

import asyncio
from contextlib import aclosing

import pytest

from voice_agent.application.speech.number_batches import number_batches
from voice_agent.domain.speech.numbers import SpeechPart


async def test_timeout_without_new_input_keeps_the_same_pending_read():
    release = asyncio.Event()
    closed = asyncio.Event()

    async def source():
        try:
            yield "12"
            await release.wait()
            yield "99元。"
        finally:
            closed.set()

    async with asyncio.timeout(2), aclosing(number_batches(source())) as batches:
        assert await anext(batches) == [SpeechPart("12", "passthrough")]
        assert not closed.is_set()
        release.set()
        assert await anext(batches) == [SpeechPart("99元", "passthrough"), SpeechPart("。")]
        assert await anext(batches, None) is None
    assert closed.is_set()


async def test_cancel_while_reading_discards_candidate_and_closes_reader():
    reading = asyncio.Event()
    closed = asyncio.Event()

    async def source():
        try:
            yield "35"
            reading.set()
            await asyncio.Future()
        finally:
            closed.set()

    async with asyncio.timeout(2), aclosing(number_batches(source())) as batches:
        read = asyncio.create_task(anext(batches))
        await reading.wait()
        read.cancel()
        with pytest.raises(asyncio.CancelledError):
            await read
    assert closed.is_set()


async def test_cancellation_has_priority_when_timeout_is_already_due(monkeypatch):
    monkeypatch.setattr("voice_agent.domain.speech.numbers._IDLE_SECONDS", 0)

    async def source():
        yield "35"
        consumer.cancel()
        await asyncio.Future()

    async with asyncio.timeout(2), aclosing(number_batches(source())) as batches:
        consumer = asyncio.create_task(anext(batches))
        with pytest.raises(asyncio.CancelledError):
            await consumer


async def test_source_error_never_flushes_a_partial_number():
    async def source():
        yield "报价35"
        raise ValueError("source failed")

    batches = number_batches(source())
    assert await anext(batches) == [SpeechPart("报价")]
    with pytest.raises(ValueError, match="source failed"):
        await anext(batches)
