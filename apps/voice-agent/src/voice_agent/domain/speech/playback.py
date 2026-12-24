"""根据可信的字词时间或完整片段确认已播文本。"""

from dataclasses import dataclass, field
import math


@dataclass(slots=True)
class SynthesisSegment:
    """单次合成的文本及相对于本段音频开头的结束时间。"""

    text: str
    audio_duration: float = 0.0
    complete: bool = False
    _word_ends: list[tuple[float, int]] = field(default_factory=list)
    _alignment_lost: bool = False

    def add_word(self, word: str, end_time: float | None) -> None:
        token = word.strip()
        if not token or self._alignment_lost:
            return
        previous_time, previous_index = self._word_ends[-1] if self._word_ends else (0.0, 0)
        candidate = self.text[previous_index:].lstrip()
        if (
            end_time is None
            or not math.isfinite(end_time)
            or end_time <= 0
            or end_time < previous_time
            or not candidate.startswith(token)
        ):
            self._alignment_lost = True
            return
        end_index = len(self.text) - len(candidate) + len(token)
        self._word_ends.append((end_time, end_index))

    def played_prefix(self, duration: float) -> str:
        if duration <= 0:
            return ""
        # 累加音频帧秒数时允许浮点误差，容差小于一个音频采样周期。
        duration += 1e-9
        if self.complete and self.audio_duration <= duration:
            return self.text
        for word_end, end_index in reversed(self._word_ends):
            if word_end <= duration:
                return self.text[:end_index]
        return ""
