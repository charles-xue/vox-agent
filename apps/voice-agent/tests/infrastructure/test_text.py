"""格式过滤与数字识别的衔接。"""

import asyncio
from contextlib import aclosing

from voice_agent.application.speech.number_batches import number_batches
from voice_agent.domain.speech.numbers import SpeechPart
from voice_agent.infrastructure.livekit.text import duplex_chunks


async def test_hyphen_inside_date_is_not_a_markdown_list_marker():
    async def source():
        yield "预约2026"
        yield "-12"
        yield "-22上门"
        await asyncio.Future()

    async with asyncio.timeout(2), aclosing(duplex_chunks(source())) as chunks:
        async with aclosing(number_batches(chunks)) as batches:
            assert await anext(batches) == [SpeechPart("预约")]
            assert await anext(batches) == [SpeechPart("2026-12-22", "date"), SpeechPart("上门")]
