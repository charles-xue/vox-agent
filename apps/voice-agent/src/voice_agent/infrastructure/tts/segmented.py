"""将普通 LiveKit TTS 引擎适配为单段合成端口。"""

from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass

from livekit import rtc
from livekit.agents import APIConnectOptions, tts

from voice_agent.domain.speech.playback import SynthesisSegment
from voice_agent.domain.speech.segmentation import has_speech
from voice_agent.infrastructure.livekit.audio_frames import audio_frames
from voice_agent.infrastructure.livekit.text import clean_segment


@dataclass
class SegmentedTTS:
    engine: tts.TTS
    conn_options: APIConnectOptions
    sample_rate: int | None

    async def synthesize_segment(self, text: str) -> AsyncGenerator[rtc.AudioFrame, None]:
        spoken_text = await clean_segment(text)
        if not has_speech(spoken_text):
            return
        async with self.engine.stream(conn_options=self.conn_options) as stream:
            stream.push_text(spoken_text)
            stream.end_input()
            playback = SynthesisSegment(spoken_text)
            async with aclosing(audio_frames(stream, self.sample_rate, segment=playback)) as frames:
                async for frame in frames:
                    yield frame
