"""使用 LiveKit 会话验证流式语音合成和插话打断。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import time

from livekit import agents, rtc
from livekit.agents import tts, vad
from livekit.agents.voice import io
import pytest

from voice_agent import pipeline_factory
from voice_agent.speech_agent import SpeechAgent, _speech_segments


@pytest.mark.parametrize(
    ("chunks", "segments"),
    [
        (["请", "稍等，正在", "查询。还有", "一项"], ["请稍等，", "正在查询。", "还有一项"]),
        (["Hi, how", " are you?", " Good!"], ["Hi,", " how are you?", " Good!"]),
        (["共1,", "200.50元，税率为0.", "05。"], ["共1,200.50元，", "税率为0.05。"]),
        (["共2.", " 请核对."], ["共2.", " 请核对."]),
        ([" ，。", " ", "无标点尾段", " "], [" 无标点尾段 "]),
        ([" ", "，，", ""], []),
    ],
)
async def test_segments_across_chunks(chunks: list[str], segments: list[str]) -> None:
    async def source() -> AsyncGenerator[str, None]:
        for chunk in chunks:
            yield chunk

    assert [segment async for segment in _speech_segments(source())] == segments


class _TestVADStream(vad.VADStream):
    async def _main_task(self) -> None:
        await asyncio.Future()

    def speech_detected(self, duration: float) -> None:
        self._event_ch.send_nowait(
            vad.VADEvent(
                type=vad.VADEventType.INFERENCE_DONE,
                speech_duration=duration,
                samples_index=round(16_000 * duration),
                timestamp=duration,
                silence_duration=0.0,
                probability=1.0,
                speaking=True,
            )
        )


class _TestVAD(vad.VAD):
    def __init__(self) -> None:
        super().__init__(capabilities=vad.VADCapabilities(update_interval=0.032))

    def stream(self) -> _TestVADStream:
        self.active_stream = _TestVADStream(self)
        return self.active_stream


class _TestTTS(tts.TTS):
    def __init__(self, *, streaming: bool = True, hold_synthesis: bool = False) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=streaming), sample_rate=24_000, num_channels=1
        )
        self.segments: list[str] = []
        self.closed_at: float | None = None
        self.hold_synthesis = hold_synthesis

    def synthesize(self, text, *, conn_options) -> tts.ChunkedStream:
        assert not self.capabilities.streaming
        self.segments.append(text)
        return _TestSynthesisChunk(tts=self, input_text=text, conn_options=conn_options)

    def stream(self, *, conn_options) -> tts.SynthesizeStream:
        assert self.capabilities.streaming
        return _TestSynthesis(tts=self, conn_options=conn_options)


class _TestSynthesisChunk(tts.ChunkedStream):
    async def _run(self, output: tts.AudioEmitter) -> None:
        output.initialize(
            request_id="test", sample_rate=24_000, num_channels=1, mime_type="audio/pcm"
        )
        output.push_frame(rtc.AudioFrame.create(24_000, 1, 480))


class _TestSynthesis(tts.SynthesizeStream):
    async def _run(self, output: tts.AudioEmitter) -> None:
        engine = self._tts
        assert isinstance(engine, _TestTTS)
        output.initialize(
            request_id="test", sample_rate=24_000, num_channels=1, mime_type="audio/pcm",
            stream=True, frame_size_ms=20,
        )
        pending = ""
        try:
            async for item in self._input_ch:
                if isinstance(item, str):
                    pending += item
                elif pending:
                    engine.segments.append(pending)
                    output.start_segment(segment_id=str(len(engine.segments)))
                    output.push_frame(rtc.AudioFrame.create(24_000, 1, 480))
                    output.end_segment()
                    pending = ""
                    if engine.hold_synthesis:
                        await asyncio.Future()
        finally:
            engine.closed_at = time.perf_counter()


class _TestAudioOutput(io.AudioOutput):
    def __init__(self) -> None:
        super().__init__(label="test", capabilities=io.AudioOutputCapabilities(pause=True))
        self.received = asyncio.Event()
        self.buffered: list[rtc.AudioFrame] = []
        self.cleared_at: float | None = None

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        self.buffered.append(frame)
        self.on_playback_started(created_at=time.time())
        self.received.set()

    def flush(self) -> None:
        super().flush()

    def clear_buffer(self) -> None:
        if self.buffered:
            self.cleared_at = time.perf_counter()
            self.buffered.clear()
            self.on_playback_finished(playback_position=0, interrupted=True)

    def pause(self) -> None:
        raise AssertionError("Expected cancellation instead of pausing speech")


@pytest.mark.parametrize("streaming", [True, False], ids=["streaming", "non-streaming"])
async def test_tts_node_synthesizes_all_segments_in_order(streaming: bool) -> None:
    engine = _TestTTS(streaming=streaming)
    session = agents.AgentSession(tts=engine)
    agent = SpeechAgent(instructions="test")

    async def source() -> AsyncGenerator[str, None]:
        yield "请**稍等**，正在"
        yield "查询。"
        yield "谢谢"

    try:
        await session.start(agent=agent)
        frames = [frame async for frame in agent.tts_node(source(), agents.ModelSettings())]
        assert engine.segments == ["请稍等，", "正在查询。", "谢谢"]
        assert sum(frame.duration for frame in frames) >= 0.060
    finally:
        await session.aclose()


@pytest.mark.parametrize("greeting", [False, True], ids=["llm-reply", "greeting"])
async def test_vad_interrupts_current_speech_within_budget(
    monkeypatch: pytest.MonkeyPatch, greeting: bool, record_property
) -> None:
    detector = _TestVAD()
    engine = _TestTTS(hold_synthesis=True)
    output = _TestAudioOutput()
    llm_closed_at = None

    class TestAgent(SpeechAgent):
        async def llm_node(self, chat_ctx, tools, model_settings):
            nonlocal llm_closed_at
            try:
                yield "首段，尚未完成的尾段"
                await asyncio.Future()
            finally:
                llm_closed_at = time.perf_counter()

    # 使用正式的会话工厂和 TTS 节点，模型流由离线替身提供。
    monkeypatch.setattr(pipeline_factory, "build_stt", lambda *args: None)
    monkeypatch.setattr(pipeline_factory, "build_tts", lambda *args, **kwargs: engine)
    session = pipeline_factory.create_agent_session(
        vad_instance=detector, env={"DASHSCOPE_API_KEY": "test"}
    )
    session.output.audio = output
    try:
        await session.start(agent=TestAgent(instructions="test"))
        handle = session.say("首段，", allow_interruptions=True) if greeting else session.generate_reply()
        await asyncio.wait_for(output.received.wait(), timeout=2)
        assert engine.segments == ["首段，"]
        if not greeting:
            assert llm_closed_at is None

        detector.active_stream.speech_detected(0.192)
        await asyncio.sleep(0.032)
        assert not handle.interrupted
        assert output.buffered

        detected_at = time.perf_counter()
        detector.active_stream.speech_detected(0.224)
        await asyncio.wait_for(handle.wait_for_playout(), timeout=2)

        assert handle.interrupted
        assert output.buffered == []
        assert engine.segments == ["首段，"]
        assert output.cleared_at is not None
        assert engine.closed_at is not None
        assert 0 <= output.cleared_at - detected_at <= 0.050
        assert 0 <= engine.closed_at - detected_at <= 0.050
        record_property("clear_audio_ms", (output.cleared_at - detected_at) * 1000)
        record_property("cancel_tts_ms", (engine.closed_at - detected_at) * 1000)
        if not greeting:
            assert llm_closed_at is not None
            assert 0 <= llm_closed_at - detected_at <= 0.050
            record_property("cancel_llm_ms", (llm_closed_at - detected_at) * 1000)
    finally:
        await session.aclose()
