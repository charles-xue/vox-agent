"""按领域缓冲区给出的截止时间调度读取。"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable

from voice_agent.domain.speech.numbers import NumberBuffer, SpeechPart


async def number_batches(text: AsyncIterable[str]) -> AsyncGenerator[list[SpeechPart], None]:
    """超时只唤醒发送端。继续等待原读取，避免取消上游或并发读取同一个迭代器。"""
    clock = asyncio.get_running_loop().time
    chunks = aiter(text)
    buffer = NumberBuffer()
    read = None
    try:
        while True:
            if buffer.deadline is not None:
                if read is None:
                    read = asyncio.ensure_future(anext(chunks))
                done, _ = await asyncio.wait([read], timeout=max(0, buffer.deadline - clock()))
                if not done:
                    if parts := buffer.feed("", clock()):
                        yield parts
                    continue
            try:
                chunk = await read if read is not None else await anext(chunks)
            except StopAsyncIteration:
                if parts := buffer.finish():
                    yield parts
                return
            read = None
            if parts := buffer.feed(chunk, clock()):
                yield parts
    finally:
        if read is not None:
            read.cancel()
            await asyncio.gather(read, return_exceptions=True)
