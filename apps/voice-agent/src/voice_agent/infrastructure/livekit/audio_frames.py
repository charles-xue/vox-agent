"""重采样并为播放出口保留时间戳与片段身份。"""

from collections.abc import AsyncGenerator, Callable

from livekit import rtc
from livekit.agents import tts, utils
from livekit.agents.types import TimedString, USERDATA_TIMED_TRANSCRIPT, USERDATA_TTS_STARTED_TIME

from voice_agent.domain.speech.playback import SynthesisSegment
from voice_agent.infrastructure.livekit.audio_output import PLAYBACK_SEGMENT


async def audio_frames(
    stream: tts.SynthesizeStream,
    sample_rate: int | None,
    *,
    segment: SynthesisSegment | None = None,
    current_segment: Callable[[], SynthesisSegment] | None = None,
) -> AsyncGenerator[rtc.AudioFrame, None]:
    resampler = None
    first_provider_segment = None
    synthesis_start = None
    pending_words: list[TimedString] = []

    def tag(frame: rtc.AudioFrame) -> rtc.AudioFrame:
        assert segment is not None
        if synthesis_start is not None:
            frame.userdata[USERDATA_TTS_STARTED_TIME] = synthesis_start
        if pending_words:
            frame.userdata[USERDATA_TIMED_TRANSCRIPT] = pending_words.copy()
            pending_words.clear()
        frame.userdata[PLAYBACK_SEGMENT] = segment
        segment.audio_duration += frame.duration
        return frame

    async for audio in stream:
        frame = audio.frame
        if first_provider_segment is None:
            first_provider_segment = audio.segment_id
            if sample_rate is not None and frame.sample_rate != sample_rate:
                # SDK 重采样会丢失帧上的段标记，先在此处完成重采样。
                resampler = rtc.AudioResampler(
                    frame.sample_rate, sample_rate, num_channels=frame.num_channels
                )
        words = frame.userdata.get(USERDATA_TIMED_TRANSCRIPT, ())
        if current_segment is not None:
            # 服务端事件可在对应帧送出后修订时间戳，播放出口持有同一个对象。
            segment = current_segment()
        else:
            assert segment is not None
            if audio.segment_id == first_provider_segment:
                for word in words:
                    segment.add_word(str(word), word.end_time if utils.is_given(word.end_time) else None)
        synthesis_start = synthesis_start or frame.userdata.get(USERDATA_TTS_STARTED_TIME)
        if resampler is not None:
            pending_words.extend(words)
        output_frames = resampler.push(frame) if resampler is not None else (frame,)
        for output_frame in output_frames:
            yield tag(output_frame)

    if segment is None:
        return
    if resampler is not None:
        for frame in resampler.flush():
            yield tag(frame)
    segment.complete = True
