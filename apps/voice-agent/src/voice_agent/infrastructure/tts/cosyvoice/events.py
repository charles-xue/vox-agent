"""在供应商事件和 LiveKit 转录之间转换，时间轴只接受领域值。"""

import logging

from livekit.agents.voice.io import TimedString

from voice_agent.domain.speech.timeline import SentenceTimeline, Word

logger = logging.getLogger(__name__)


def _integer(value: object) -> int | None:
    return value if type(value) is int else None


class CosyVoiceSegment(SentenceTimeline):
    def update(self, output: dict, pcm_seconds: float) -> list[TimedString]:
        sentence = output.get("sentence")
        if not isinstance(sentence, dict):
            return []
        index = _integer(sentence.get("index"))
        if index is None:
            return []
        original = output.get("original_text")
        raw_words = sentence.get("words")
        words = []
        if isinstance(raw_words, list):
            for raw in raw_words:
                if not isinstance(raw, dict):
                    continue
                start = _integer(raw.get("begin_index"))
                if start is None:
                    continue
                # 起点已知但其他字段无效时仍保留缺口，避免越过不可信字词。
                text = raw.get("text")
                words.append(Word(
                    start, _integer(raw.get("end_index")),
                    text if isinstance(text, str) else None,
                    _integer(raw.get("begin_time")), _integer(raw.get("end_time")),
                ))
        aligned = self.revise(
            index, original.strip() if isinstance(original, str) else "", words,
            pcm_seconds if output.get("type") == "sentence-end" else None,
        )
        for result in aligned:
            logger.info(
                "[TTS] CosyVoice sentence=%d aligned_words=%d end_ms=%.1f",
                result.index, len(result.words), result.end_seconds * 1000,
            )
        return [
            TimedString(text=item.text, start_time=item.start_time, end_time=item.end_time)
            for result in aligned for item in result.words
        ]
