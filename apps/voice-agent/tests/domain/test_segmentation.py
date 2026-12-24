"""跨块断句与数字保护。"""

from collections.abc import AsyncGenerator

import pytest

from voice_agent.domain.speech.segmentation import speech_segments


@pytest.mark.parametrize(
    ("chunks", "segments"),
    [
        (["请", "稍等，正在", "查询。还有", "一项"], ["请稍等，", "正在查询。", "还有一项"]),
        (["Hi, how", " are you?", " Good!"], ["Hi,", " how are you?", " Good!"]),
        (["共1,", "200.50元，税率为0.", "05。"], ["共1,200.50元，", "税率为0.05。"]),
        (["共2.", " 请核对."], ["共2.", " 请核对."]),
        ([" ，。", " ", "无标点尾段", " "], [" 无标点尾段 "]),
        ([" ", "，，", ""], []),
    ],
)
async def test_segments_across_chunks(chunks: list[str], segments: list[str]) -> None:
    async def source() -> AsyncGenerator[str, None]:
        for chunk in chunks:
            yield chunk

    assert [segment async for segment in speech_segments(source())] == segments
