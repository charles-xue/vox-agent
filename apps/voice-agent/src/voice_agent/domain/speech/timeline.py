"""按原文维护可修订的句子时间轴。"""

from dataclasses import dataclass, field
import logging

from voice_agent.domain.speech.alignment import SourceBoundaries, SpokenAlignment, punctuation_only
from voice_agent.domain.speech.playback import SynthesisSegment
from voice_agent.domain.speech.pronunciation import SpeechScript

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Word:
    start: int
    stop: int | None
    text: str | None
    start_ms: int | None
    end_ms: int | None


@dataclass(frozen=True, slots=True)
class AlignedText:
    text: str
    start_time: float
    end_time: float


@dataclass(frozen=True, slots=True)
class AlignedSentence:
    index: int
    words: list[AlignedText]
    end_seconds: float


@dataclass
class _Sentence:
    original: str = ""
    words: dict[int, Word] = field(default_factory=dict)
    end: float | None = None


class SentenceTimeline(SynthesisSegment):
    """服务端按句修订时间戳。朗读文本、原文和播放时间分别维护。"""

    def __init__(self, script: SpeechScript | None = None) -> None:
        super().__init__("")
        self._script = script
        self._spoken = ""
        self._sentence = 0
        self._pending: dict[int, _Sentence] = {}
        self._text_offset = 0
        self._sentence_start = 0.0
        self._previous_ends = 0
        self._alignment: SpokenAlignment | None = None
        self._boundary_key = None
        self._boundaries: SourceBoundaries

    def append_spoken(self, chunk: str) -> None:
        """按本次连接实际发送的朗读长度推进原文，排队中的内容不参与对齐。"""
        self._spoken += chunk
        if self._script is None:
            self.text = self._spoken
        else:
            self.text = self._script.source[:self._source_end(len(self._spoken))]

    def _source_end(self, position: int) -> int:
        return self._script.source_end(position) if self._script is not None else position

    def _source_boundaries(self) -> SourceBoundaries:
        script = self._script
        # 后续输入只能收紧已发范围内的边界，不能凭排队中的字符推进时间轴。
        source = script.source if script is not None else self.text
        open_text = script is not None and not script.finished
        open_digits = open_text and script is not None and script.open_digits
        key = (source, open_text, open_digits)
        if key != self._boundary_key:
            self._boundaries = SourceBoundaries(source, open_digits=open_digits, open_text=open_text)
            self._boundary_key = key
        return self._boundaries

    def played_prefix(self, duration: float) -> str:
        prefix = super().played_prefix(duration)
        # 在读取时才决定最后可用位置，后续输入可能刚刚补全一个跨句数词。
        return prefix[:self._source_boundaries().safe_end(len(prefix))]

    def revise(
        self, index: int, original: str, words: list[Word], end_seconds: float | None
    ) -> list[AlignedSentence]:
        if index < self._sentence:
            return []
        current = self._pending.setdefault(index, _Sentence())
        if original:
            current.original = original
        for word in words:
            # 服务端可将几个小词合并为一个，覆盖原来的中间起点。
            if word.stop is not None and word.stop > word.start + 1:
                for key in [k for k in current.words if word.start < k < word.stop]:
                    del current.words[key]
            current.words[word.start] = word
        if current.end is None and end_seconds is not None and end_seconds > 0:
            current.end = end_seconds

        # 允许下一句先到达。只有前一句的完整范围确定后才能输出定稿。
        aligned = []
        while self._sentence in self._pending:
            current = self._pending[self._sentence]
            result = self._align_sentence(current)
            if result is None:
                break
            aligned.append(result)
            del self._pending[self._sentence]
            self._sentence += 1
        return aligned

    def _align_sentence(self, sentence: _Sentence) -> AlignedSentence | None:
        spoken = self._spoken if self._script is not None else self.text
        if self._alignment is None or self._alignment.text != spoken:
            self._alignment = SpokenAlignment(spoken, self._script)
        start = self._text_offset
        positions = self._alignment.positions(sentence.original, start, len(spoken))
        del self._word_ends[self._previous_ends:]
        if len(positions) <= len(sentence.original) or positions[-1] <= start:
            if sentence.end is not None:
                logger.warning("[TTS] 句子范围待确认 sentence=%d offset=%d", self._sentence, start)
            return None
        stop = positions[-1]
        final = sentence.end
        if final is not None and final <= self._sentence_start:
            return None
        words = self._match_words(self._alignment, sentence, start, stop)
        if final is None:
            return None
        # 无可信字词时，只要句子范围和 PCM 结束时间独立可证，就能从句末恢复。
        # 服务端可能省略句号，也可能在下一次事件中单独返回它。只推进已核对的游标。
        self._text_offset = stop
        sentence_stop = self._alignment.sentence_end(stop)
        end = self._source_boundaries().trim(self._source_end(sentence_stop), sentence_end=True)
        self._word_ends.append((final, end))
        self._previous_ends = len(self._word_ends)
        self._sentence_start = final
        return AlignedSentence(self._sentence, words, final)

    def _match_words(
        self, alignment: SpokenAlignment, sentence: _Sentence, start: int, stop: int,
    ) -> list[AlignedText]:
        words = sorted(sentence.words.items())
        # 一次对齐整段，允许服务端将同一个数字的等价读法拆成多个词。
        tokens = "".join(w.text for _, w in words if w.text is not None)
        positions = alignment.positions(tokens, start, stop)
        cursor = 0
        next_index = 0 if start == 0 else None
        previous_end = self._sentence_start
        boundaries = self._source_boundaries()
        previous_sentence_end = self._word_ends[-1][1] if self._word_ends else 0
        source_cursor = boundaries.safe_end(previous_sentence_end)
        token_start = None
        aligned = []
        for index, word in words:
            token = word.text
            end_index = word.stop
            begin, end = word.start_ms, word.end_ms
            if (
                index < 0 or end_index is None or end_index <= index
                or not token
                or cursor + len(token) >= len(positions)
                or (next_index is not None and not alignment.permits_gap(
                    positions[cursor], index - next_index, stop
                ))
            ):
                break
            cursor += len(token)
            next_index = end_index
            # 供应商可能用零时长标点占位。它不能单独确认播报，也不改变前一词时间。
            if punctuation_only(token):
                continue
            if (
                begin is None or end is None
                or not 0 <= begin < end <= 2**31 - 1
                or begin / 1000 < previous_end
                or (sentence.end is not None and end / 1000 > sentence.end)
            ):
                break
            previous_end = end / 1000
            raw_end = self._source_end(positions[cursor])
            source_end = max(previous_sentence_end, boundaries.trim(raw_end))
            self._word_ends.append((previous_end, source_end))
            if sentence.end is None:
                continue
            if token_start is None:
                token_start = begin / 1000
            source_end = boundaries.safe_end(source_end)
            if source_end <= source_cursor:
                continue
            aligned.append(AlignedText(
                text=self.text[source_cursor:source_end],
                start_time=token_start if token_start is not None else begin / 1000,
                end_time=previous_end,
            ))
            source_cursor = source_end
            token_start = None
        return aligned
