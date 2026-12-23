"""保留数字内部的分隔符和普通文字的句末标点。"""

from collections.abc import AsyncGenerator, AsyncIterable, Iterator
import re

from voice_agent.domain.speech.numbers import SpeechPart


_PUNCTUATION = "，。！？；、,.!?;"
# 查看数字后逗号或句点的下一个字符，以保留 1,000 或 3.14 等数字。
_BOUNDARY = re.compile(r"[，。！？；、!?;]|(?<!\d)[,.]|[,.](?=\D)")


def has_speech(text: str) -> bool:
    return bool(text.strip().rstrip(_PUNCTUATION).strip())


async def speech_segments(text: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    pending = ""
    async for chunk in text:
        scan_from = max(0, len(pending) - 1)
        pending += chunk
        start = 0
        for boundary in _BOUNDARY.finditer(pending, scan_from):
            segment = pending[start : boundary.end()]
            start = boundary.end()
            if has_speech(segment):
                yield segment
        pending = pending[start:]

    if has_speech(pending):
        yield pending


def phrases(parts: list[SpeechPart]) -> Iterator[list[SpeechPart]]:
    # 只在普通文字中切分，数字内部的千分位和小数点随完整表达式提交。
    phrase = []
    for part in parts:
        if part.kind != "text":
            phrase.append(part)
            continue
        start = 0
        for boundary in _BOUNDARY.finditer(part.text):
            if not phrase and boundary.start() == start:
                continue
            phrase.append(SpeechPart(part.text[start:boundary.end()]))
            yield phrase
            phrase = []
            start = boundary.end()
        if start < len(part.text):
            phrase.append(SpeechPart(part.text[start:]))
    if phrase:
        yield phrase
