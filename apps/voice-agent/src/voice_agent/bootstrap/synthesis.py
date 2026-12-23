"""将当前会话的 TTS 与播放出口绑定到合成用例。"""

from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import aclosing

from livekit import agents, rtc
from livekit.agents import tts
from livekit.agents.voice import io

from voice_agent.application.speech.synthesis import synthesize_duplex, synthesize_segments
from voice_agent.infrastructure.livekit.audio_output import PlaybackAudioOutput
from voice_agent.infrastructure.livekit.text import duplex_chunks
from voice_agent.infrastructure.tts.cosyvoice.engine import CosyVoiceTTS
from voice_agent.infrastructure.tts.segmented import SegmentedTTS


def wrap_output(output: io.AudioOutput) -> io.AudioOutput:
    return output if isinstance(output, PlaybackAudioOutput) else PlaybackAudioOutput(output)


async def synthesize(
    session: agents.AgentSession, text: AsyncIterable[str],
) -> AsyncGenerator[rtc.AudioFrame, None]:
    engine = session.tts
    if engine is None:
        raise RuntimeError("SpeechAgent requires a TTS engine")

    output = session.output.audio
    sample_rate = output.sample_rate if output is not None else None
    options = session.conn_options.tts_conn_options
    if isinstance(engine, CosyVoiceTTS):
        async with (
            aclosing(duplex_chunks(text)) as filtered,
            aclosing(synthesize_duplex(
                filtered, lambda: engine.stream(conn_options=options), sample_rate,
            )) as frames,
        ):
            async for frame in frames:
                yield frame
        return

    adapter = None if engine.capabilities.streaming else tts.StreamAdapter(tts=engine)
    try:
        synthesizer = SegmentedTTS(adapter or engine, options, sample_rate)
        async with aclosing(synthesize_segments(text, synthesizer)) as frames:
            async for frame in frames:
                yield frame
    finally:
        if adapter is not None:
            await adapter.aclose()
