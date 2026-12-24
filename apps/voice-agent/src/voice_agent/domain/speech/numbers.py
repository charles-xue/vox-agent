"""在同一轮双向合成中识别跨块数字，保留原文和业务类型。"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
import logging
import re
from typing import Literal

logger = logging.getLogger(__name__)

_IDLE_SECONDS = .080
_MAX_SECONDS = .200
_MAX_LENGTH = 32
_CONTEXT_LENGTH = 16
_SEPARATORS = ".,:：-年月"
_UNITS = "元%栋日"
_SEPARATOR = f"[{re.escape(_SEPARATORS)}]"
# 数字间的分隔符属于候选。块尾的分隔符暂存到下一个字符到达。
_CANDIDATE = re.compile(rf"[0-9]+(?:{_SEPARATOR}[0-9]+)*(?:[{_UNITS}]|{_SEPARATOR}\Z)?")
_HINT = re.compile(r"(电话(?:号码)?|热线|订单号)\s*[是为]?\s*[:：]?\s*\Z")
_DATE = re.compile(r"([0-9]{4})(?:-([0-9]{2})-([0-9]{2})|年([0-9]{1,2})月([0-9]{1,2})日)")

Kind = Literal["text", "money", "time", "date", "phone", "order", "percent", "building",
               "literal", "passthrough"]


@dataclass(frozen=True, slots=True)
class SpeechPart:
    text: str
    kind: Kind = "text"


def _classify(value: str, left: str, right: str) -> Kind:
    hint = _HINT.search(left)
    if right and right.isascii() and right.isalpha() and value[-1] not in _UNITS:
        return "literal"
    if hint:
        if hint[1] == "订单号":
            return "order" if value.isdecimal() else "literal"
        return "phone" if re.fullmatch(r"[0-9]+(?:-[0-9]+)*", value) else "literal"
    if re.search(r"[A-Za-z_+.-]\Z", left):
        return "literal"
    if re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?元", value):
        return "money"
    if re.fullmatch(r"(?:[01]?[0-9]|2[0-3])[:：][0-5][0-9]", value):
        return "time"
    if match := _DATE.fullmatch(value):
        try:
            date(int(match[1]), int(match[2] or match[4]), int(match[3] or match[5]))
        except ValueError:
            return "literal"
        return "date"
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?%", value):
        return "percent"
    if re.fullmatch(r"[0-9]+栋", value):
        return "building"
    return "literal"


def number_ranges(text: str) -> Iterator[tuple[int, int, SpeechPart]]:
    """为已经发送的原文重新识别数字范围，包含超时分批透传的尾数。"""
    for match in _CANDIDATE.finditer(text):
        start, end = match.span()
        value = match[0]
        left = text[max(0, start - _CONTEXT_LENGTH):start]
        kind = "literal" if len(value) > _MAX_LENGTH else _classify(value, left, text[end:end + 1])
        yield start, end, SpeechPart(value, kind)


class NumberBuffer:
    """只保留最后一个未闭合的候选。时间取自调用方的单调时钟。"""

    def __init__(self) -> None:
        self._pending = ""
        self._left = ""
        self._started = 0.0
        self._passthrough = False
        self._after_separator = False
        self.deadline: float | None = None

    def _fallback(self, text: str, now: float, reason: str) -> SpeechPart:
        logger.info("[TTS] numeric fallback=%s wait_ms=%.1f", reason, (now - self._started) * 1000)
        self._passthrough = True
        self._after_separator = text[-1] in _SEPARATORS
        self._left = ""
        self._pending = ""
        self.deadline = None
        return SpeechPart(text, "passthrough")

    def _continuation(self, text: str) -> int:
        # 透传后只记录边界，不能把同一表达式的尾数重新识别为金额。
        for i, ch in enumerate(text):
            if "0" <= ch <= "9":
                self._after_separator = False
            elif ch in _SEPARATORS and not self._after_separator:
                self._after_separator = True
            else:
                self._passthrough = False
                return i + int(ch in _UNITS and not self._after_separator)
        return len(text)

    def _context(self, text: str, end: int) -> str:
        return (self._left + text[max(0, end - _CONTEXT_LENGTH):end])[-_CONTEXT_LENGTH:]

    def feed(self, chunk: str, now: float) -> list[SpeechPart]:
        parts = []
        if self.deadline is not None and now >= self.deadline:
            reason = "total" if self.deadline == self._started + _MAX_SECONDS else "idle"
            parts.append(self._fallback(self._pending, now, reason))
        if not chunk:
            return parts
        if self._passthrough:
            end = self._continuation(chunk)
            if end:
                parts.append(SpeechPart(chunk[:end], "passthrough"))
            chunk = chunk[end:]

        text = self._pending + chunk
        start = 0
        for match in _CANDIDATE.finditer(text):
            if match.start() > start:
                parts.append(SpeechPart(text[start:match.start()]))
            value = match[0]
            start = match.end()
            left = self._context(text, match.start())
            if start == len(text) and value[-1] not in _UNITS:
                if not self._pending or match.start():
                    self._started = now
                self._left = left
                if len(value) >= _MAX_LENGTH:
                    parts.append(self._fallback(value, now, "length"))
                else:
                    self._pending = value
                    self.deadline = min(self._started + _MAX_SECONDS, now + _IDLE_SECONDS)
                return parts
            right = text[start:start + 1]
            # 保持与逐字输入相同的上限。单位立即闭合，分隔符还需要看下一字。
            width = len(value) - int(value[-1] in _UNITS)
            if value[-1] not in _UNITS and right and right in _SEPARATORS:
                width += 1
            kind = "passthrough" if width >= _MAX_LENGTH else _classify(value, left, right)
            parts.append(SpeechPart(value, kind))
        if start < len(text):
            parts.append(SpeechPart(text[start:]))
        self._left = self._context(text, len(text))
        self._pending = ""
        self.deadline = None
        return parts

    def finish(self) -> list[SpeechPart]:
        value, self._pending = self._pending, ""
        self.deadline = None
        if not value:
            return []
        if value[-1] in _SEPARATORS:
            return [SpeechPart(value[:-1], _classify(value[:-1], self._left, "")),
                    SpeechPart(value[-1])]
        return [SpeechPart(value, _classify(value, self._left, ""))]
