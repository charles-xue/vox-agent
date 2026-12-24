"""给中文双向合成生成朗读文本，保留原文及其可提交位置。"""

import re

from voice_agent.domain.speech.numbers import SpeechPart

_DIGITS = str.maketrans("0123456789", "零一二三四五六七八九")
_GROUP_UNITS = ("", "万", "亿", "万亿")


def _integer(digits: str) -> str:
    """四位一组读出已校验的非负整数。只在整个数开头省略“一十”的“一”。"""
    digits = digits.lstrip("0")
    if not digits:
        return "零"
    digits = digits.zfill((len(digits) + 3) // 4 * 4)
    result = ""
    gap = False
    for start in range(0, len(digits), 4):
        group = digits[start:start + 4]
        if group == "0000":
            gap = True
            continue
        if result and (gap or group[0] == "0"):
            result += "零"
        gap = False
        part = ""
        for digit, unit in zip(group, ("千", "百", "十", "")):
            if digit != "0":
                part += digit.translate(_DIGITS) + unit
            elif part and not part.endswith("零"):
                part += "零"
        result += part.rstrip("零") + _GROUP_UNITS[(len(digits) - start) // 4 - 1]
    return result[1:] if result.startswith("一十") else result


def _money(yuan: str, fraction: str) -> str:
    # 避免浮点运算改变角分，0.50 元和 0.05 元分别读“五角”和“五分”。
    jiao, fen = fraction.ljust(2, "0")
    result = _integer(yuan) + "元" if yuan.strip("0") else ""
    if jiao != "0":
        result += jiao.translate(_DIGITS) + "角"
    elif result and fen != "0":
        result += "零"
    if fen != "0":
        result += fen.translate(_DIGITS) + "分"
    return result or "零元"


def pronounce(part: SpeechPart) -> str:
    """只转换识别器已经确认类型的完整表达式，透传片段不做二次识别。"""
    value = part.text
    if part.kind in ("phone", "order"):
        return value.replace("-", "").translate(_DIGITS)
    if part.kind == "time":
        hour, minute = re.split("[:：]", value)
        if minute == "00":
            return _integer(hour) + "点整"
        minutes = minute.translate(_DIGITS) if minute.startswith("0") else _integer(minute)
        return _integer(hour) + "点" + minutes + "分"
    if part.kind == "date":
        year, month, day = re.split("[-年月]", value.removesuffix("日"))
        return year.translate(_DIGITS) + "年" + _integer(month) + "月" + _integer(day) + "日"
    if part.kind in ("money", "percent", "building"):
        whole, _, fraction = value[:-1].replace(",", "").partition(".")
        if len(whole.lstrip("0")) > 4 * len(_GROUP_UNITS):
            return value
        if part.kind == "money":
            return _money(whole, fraction)
        if part.kind == "percent":
            decimal = "点" + fraction.translate(_DIGITS) if fraction else ""
            return "百分之" + _integer(whole) + decimal
        return _integer(whole) + "栋"
    return value


def digit_reading(value: str) -> str | None:
    """部分音色在原样透传时逐位报数。仅接受每一位和单位都相符的读法。"""
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?[元栋]?", value):
        return value.translate(_DIGITS).replace(".", "点")
    return None


class SpeechScript:
    """一轮合成共享一份原文。下标为朗读字符数，值为可提交的原文字符数。"""

    def __init__(self) -> None:
        self.source = ""
        self._ends = [0]
        self.originals: dict[int, tuple[int, str]] = {}
        self.open_digits = False
        self.finished = False

    def append(self, parts: list[SpeechPart]) -> str:
        spoken = []
        for part in parts:
            reading = pronounce(part)
            self.open_digits = part.kind == "passthrough" and part.text[-1:] not in "元%栋日"
            start = len(self.source)
            self.source += part.text
            if reading == part.text:
                self._ends.extend(range(start + 1, len(self.source) + 1))
            else:
                # 即使读法恰好与原文等长，也只能在整个表达式读完后提交。
                position = len(self._ends) - 1
                self.originals[position] = position + len(reading), part.text
                self._ends.extend([start] * (len(reading) - 1))
                self._ends.append(len(self.source))
            spoken.append(reading)
        return "".join(spoken)

    def source_end(self, spoken_end: int) -> int:
        return self._ends[spoken_end]
