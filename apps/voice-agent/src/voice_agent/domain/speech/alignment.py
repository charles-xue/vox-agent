"""只在连续、可解释的文字范围内将服务端字词对齐到朗读文本和原文。"""

import re

from voice_agent.domain.speech.pronunciation import SpeechScript, digit_reading, pronounce
from voice_agent.domain.speech.numbers import number_ranges

_PAUSES = "，,、；;：: \t\r\n"
_STOPS = "。！？.!?"
_CN_DIGIT = "零〇一二两三四五六七八九十百千万亿"
_CN_NUMBER = re.compile(
    rf"[{_CN_DIGIT}]+(?P<unit>"
    rf"元(?:零?[一二两三四五六七八九]角)?(?:零?[一二两三四五六七八九]分)?"
    rf"|点(?:整|半|[{_CN_DIGIT}]+分?)?|角(?:[一二两三四五六七八九]分)?|分|栋)?"
)


class SourceBoundaries:
    """截断位置以原文为准，数词内部的任意位置都回退到数词起点。"""

    def __init__(self, source: str, *, open_digits: bool, open_text: bool) -> None:
        self.source = source
        self._ends = list(range(len(source) + 1))
        for start, end, _ in number_ranges(source):
            self._protect(start, end, open_digits and end == len(source))
        for match in _CN_NUMBER.finditer(source):
            start, end = match.span()
            unit = match["unit"] or ""
            # 末尾的“三千”“十四点”“十元零五”等仍可能在下一个块中延长。
            pending = open_text and end == len(source) and not unit.endswith(("分", "整", "半", "栋"))
            if unit or pending:
                if pending and start and source[start - 1] in "元角":
                    start = self._ends[start - 1]
                self._protect(start, end, pending)

    def _protect(self, start: int, end: int, pending: bool) -> None:
        for i in range(start + 1, end + int(pending)):
            self._ends[i] = start

    def safe_end(self, offset: int) -> int:
        end = self._ends[offset]
        return self.trim(end, sentence_end=True) if end < offset else end

    def trim(self, offset: int, *, sentence_end: bool = False) -> int:
        ignore = _PAUSES if sentence_end else _PAUSES + _STOPS
        while offset and self.source[offset - 1] in ignore:
            offset -= 1
        return offset


def _separator(text: str, offset: int) -> bool:
    ch = text[offset]
    if ch not in _PAUSES + _STOPS:
        return False
    # 缺失小数点会改变数值。数字之间的半角逗号、点和时间冒号必须一致。
    return not (ch in ",.:：" and 0 < offset < len(text) - 1
                and text[offset - 1].isdigit() and text[offset + 1].isdigit())


def punctuation_only(token: str) -> bool:
    return bool(token) and not token.strip(_PAUSES + _STOPS)


class SpokenAlignment:
    """从已知起点向前匹配，禁止搜索后文来跳过无法解释的缺口。"""

    def __init__(self, spoken: str, script: SpeechScript | None) -> None:
        self.text = spoken
        self._alternatives: dict[int, tuple[int, tuple[str, ...]]] = {}
        for start, end, part in number_ranges(spoken):
            self._register(start, end, pronounce(part), part.text)
        if script:
            for start, (end, original) in script.originals.items():
                if end <= len(spoken):
                    self._register(start, end, original, original)

    def _register(self, start: int, end: int, alternate: str, original: str) -> None:
        options = (alternate, digit_reading(original))
        spellings = tuple(s for s in options if s and s != self.text[start:end])
        if spellings:
            self._alternatives[start] = end, spellings

    def positions(self, observed: str, start: int, limit: int) -> list[int]:
        """每消耗一个事件字符，记录对应的朗读末端。返回长度不足表示匹配中断。"""
        positions = [start]
        cursor = start
        i = 0
        while i < len(observed):
            if _separator(observed, i):
                if cursor < limit and _separator(self.text, cursor):
                    cursor += 1
                positions.append(cursor)
                i += 1
                continue
            while cursor < limit and _separator(self.text, cursor):
                cursor += 1
            if cursor >= limit:
                break
            alternate = self._alternatives.get(cursor)
            if alternate is not None:
                end, spellings = alternate
                spelling = next((s for s in spellings if observed.startswith(s, i)), None)
                if end <= limit and spelling:
                    positions.extend([cursor] * (len(spelling) - 1))
                    positions.append(end)
                    i += len(spelling)
                    cursor = end
                    continue
            if self.text[cursor] != observed[i]:
                break
            cursor += 1
            positions.append(cursor)
            i += 1
        return positions

    def permits_gap(self, cursor: int, gap: int, limit: int) -> bool:
        return 0 <= gap <= limit - cursor and all(
            _separator(self.text, i) for i in range(cursor, cursor + gap)
        )

    def sentence_end(self, cursor: int) -> int:
        while (cursor < len(self.text) and self.text[cursor] in _STOPS
               and _separator(self.text, cursor)):
            cursor += 1
        return cursor
