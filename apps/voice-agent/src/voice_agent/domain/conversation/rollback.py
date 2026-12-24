"""仅将音频出口确认播放的原文写入对话历史。"""

from collections.abc import Iterable
import math

from voice_agent.domain.speech.playback import SynthesisSegment


def confirmed_history(
    segments: Iterable[tuple[float, SynthesisSegment]],
    playback_position: float,
    captured_duration: float,
) -> tuple[float, str]:
    """返回有效截止时间与历史文本，排除已合成但尚未送达出口的音频。"""
    position = 0.0
    if math.isfinite(playback_position):
        position = max(0.0, min(playback_position, captured_duration))
    return position, "".join(
        segment.played_prefix(position - start) for start, segment in segments
    ).strip()
