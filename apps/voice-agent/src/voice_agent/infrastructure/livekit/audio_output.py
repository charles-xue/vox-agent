"""根据 LiveKit 音频出口的播放位置确认已播文本。"""

from __future__ import annotations

import logging
import unicodedata

from livekit import rtc
from livekit.agents.voice import io

from voice_agent.domain.conversation.rollback import confirmed_history
from voice_agent.domain.speech.playback import SynthesisSegment

logger = logging.getLogger(__name__)

PLAYBACK_SEGMENT = "vox.playback_segment"


class PlaybackAudioOutput(io.AudioOutput):
    """为 LiveKit 提交历史的播放事件提供可验证的文本前缀。"""

    def __init__(self, downstream: io.AudioOutput) -> None:
        super().__init__(
            label="VoxAgent playback",
            next_in_chain=downstream,
            capabilities=io.AudioOutputCapabilities(pause=True),
        )
        assert self.next_in_chain is not None
        self._downstream = self.next_in_chain
        self._captured_duration = 0.0
        self._segments: list[tuple[float, SynthesisSegment]] = []

    @property
    def sample_rate(self) -> int | None:
        return self._downstream.sample_rate

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await self._downstream.capture_frame(frame)
        await super().capture_frame(frame)
        segment = frame.userdata.get(PLAYBACK_SEGMENT)
        if isinstance(segment, SynthesisSegment) and (
            not self._segments or self._segments[-1][1] is not segment
        ):
            self._segments.append((self._captured_duration, segment))
        self._captured_duration += frame.duration

    def flush(self) -> None:
        super().flush()
        self._downstream.flush()

    def clear_buffer(self) -> None:
        self._downstream.clear_buffer()

    def on_playback_finished(
        self,
        *,
        playback_position: float,
        interrupted: bool,
        synchronized_transcript: str | None = None,
    ) -> None:
        if self._segments:
            position, synchronized_transcript = confirmed_history(
                self._segments, playback_position, self._captured_duration
            )
            logger.info(
                "[Playback] 已确认播报进度 | played_ms=%.1f played_chars=%d interrupted=%s "
                "captured_ms=%.1f cutoff_ms=%.1f punctuation_chars=%d",
                playback_position * 1000,
                len(synchronized_transcript),
                interrupted,
                self._captured_duration * 1000,
                position * 1000,
                sum(unicodedata.category(ch).startswith("P") for ch in synchronized_transcript),
            )
        self._segments.clear()
        self._captured_duration = 0.0
        super().on_playback_finished(
            playback_position=playback_position,
            interrupted=interrupted,
            synchronized_transcript=synchronized_transcript,
        )
