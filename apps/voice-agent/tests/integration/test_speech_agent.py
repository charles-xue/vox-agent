"""使用 LiveKit 会话验证流式语音合成和插话打断。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import time

from livekit import agents, rtc
from livekit.agents import llm, tts, vad
from livekit.agents.voice import io
import pytest

from voice_agent.bootstrap import pipeline, providers
from voice_agent.bootstrap.synthesis import synthesize, wrap_output
from voice_agent.domain.speech.playback import SynthesisSegment
from voice_agent.infrastructure.livekit.audio_output import PLAYBACK_SEGMENT, PlaybackAudioOutput
from voice_agent.interfaces.livekit.speech_agent import SpeechAgent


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
    def __init__(
        self,
        *,
        streaming: bool = True,
        hold_synthesis: bool = False,
        frames_per_segment: int = 1,
        word_timings: dict[str, list[io.TimedString]] | None = None,
    ) -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=streaming), sample_rate=24_000, num_channels=1
        )
        self.segments: list[str] = []
        self.closed_at: float | None = None
        self.hold_synthesis = hold_synthesis
        self.frames_per_segment = frames_per_segment
        self.word_timings = word_timings or {}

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
                    if timings := engine.word_timings.get(pending):
                        output.push_timed_transcript(timings)
                    for _ in range(engine.frames_per_segment):
                        output.push_frame(rtc.AudioFrame.create(24_000, 1, 480))
                    output.end_segment()
                    pending = ""
                    if engine.hold_synthesis:
                        await asyncio.Future()
        finally:
            engine.closed_at = time.perf_counter()


class _TestAudioOutput(io.AudioOutput):
    def __init__(self, *, sample_rate: int | None = None) -> None:
        super().__init__(
            label="test", capabilities=io.AudioOutputCapabilities(pause=True), sample_rate=sample_rate
        )
        self.received = asyncio.Event()
        self.flushed = asyncio.Event()
        self.buffered: list[rtc.AudioFrame] = []
        self.cleared_at: float | None = None
        self.playback_position = 0.0

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        if self.sample_rate is not None:
            assert frame.sample_rate == self.sample_rate
        self.buffered.append(frame)
        self.on_playback_started(created_at=time.time())
        self.received.set()

    def flush(self) -> None:
        super().flush()
        if self.buffered:
            self.flushed.set()

    def clear_buffer(self) -> None:
        if self.buffered:
            self.cleared_at = time.perf_counter()
            self.finish(interrupted=True)

    def finish(self, *, interrupted: bool = False) -> None:
        position = (
            self.playback_position if interrupted else sum(frame.duration for frame in self.buffered)
        )
        self.buffered.clear()
        self.flushed.clear()
        self.on_playback_finished(playback_position=position, interrupted=interrupted)

    def pause(self) -> None:
        raise AssertionError("Expected cancellation instead of pausing speech")


async def test_playback_cannot_advance_beyond_delivered_audio(caplog):
    sink = _TestAudioOutput()
    output = PlaybackAudioOutput(sink)
    events = []
    output.on("playback_finished", events.append)
    segment = SynthesisSegment("您，好呀")
    segment.add_word("您，好", .02)
    segment.add_word("呀", .04)
    frame = rtc.AudioFrame.create(24_000, 1, 480)
    frame.userdata[PLAYBACK_SEGMENT] = segment
    caplog.set_level("INFO", logger="voice_agent.infrastructure.livekit.audio_output")
    await output.capture_frame(frame)
    output.flush()
    sink.playback_position = .04
    output.clear_buffer()
    assert len(events) == 1
    assert events[0].synchronized_transcript == "您，好"
    assert "played_ms=40.0" in caplog.text
    assert "captured_ms=20.0 cutoff_ms=20.0 punctuation_chars=1" in caplog.text
    assert "您，好" not in caplog.text


@pytest.mark.parametrize("streaming", [True, False], ids=["streaming", "non-streaming"])
async def test_tts_node_synthesizes_all_segments_in_order(streaming: bool) -> None:
    engine = _TestTTS(streaming=streaming)
    session = agents.AgentSession(tts=engine)
    agent = SpeechAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output)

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


@pytest.mark.parametrize(
    ("greeting", "playback_position", "word_timings", "interrupted", "expected"),
    [
        (False, 0.0, [], True, []),
        (False, 0.115, [], True, ["开头，"]),
        (False, 0.150, [("继续", 0.03), ("说明", 0.07)], True, ["开头，继续"]),
        (False, 0.150, [("另外", 0.03), ("继续", 0.04)], True, ["开头，"]),
        (True, 0.150, [("继续", 0.03), ("说明", 0.07)], True, ["开头，继续"]),
        (False, 0.0, [], False, ["开头，继续说明。未播尾段。"]),
    ],
    ids=["buffered-only", "segment-fallback", "aligned-word", "unaligned-word", "greeting", "complete"],
)
async def test_next_reply_sees_only_the_played_text(
    greeting: bool,
    playback_position: float,
    word_timings: list[tuple[str, float]],
    interrupted: bool,
    expected: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    text = "开头，继续说明。未播尾段。"
    engine = _TestTTS(
        frames_per_segment=5,
        word_timings={
            "继续说明。": [io.TimedString(text=word, end_time=end) for word, end in word_timings]
        },
    )
    # 验证 TTS 与 LiveKit 音频出口采样率不同的房间路径。
    output = _TestAudioOutput(sample_rate=48_000)
    output.playback_position = playback_position
    model = providers.build_llm("dashscope", {"DASHSCOPE_API_KEY": "test"})
    session = agents.AgentSession(tts=engine, llm=model)
    session.output.audio = output
    reply_contexts: list[llm.ChatContext] = []

    class TestAgent(SpeechAgent):
        async def llm_node(self, chat_ctx, tools, model_settings):
            reply_contexts.append(chat_ctx.copy())
            yield "收到。" if chat_ctx.items[-1].text_content == "请继续" else text

    def replies(chat_ctx: llm.ChatContext) -> list[str | None]:
        return [
            item.text_content
            for item in chat_ctx.items
            if isinstance(item, llm.ChatMessage) and item.role == "assistant"
        ]

    caplog.set_level("INFO", logger="voice_agent.infrastructure.livekit.audio_output")
    try:
        await session.start(agent=TestAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output))
        first = session.say(text) if greeting else session.generate_reply(user_input="第一轮")
        await asyncio.wait_for(output.flushed.wait(), timeout=2)
        assert engine.segments == ["开头，", "继续说明。", "未播尾段。"]
        if interrupted:
            first.interrupt()
        else:
            output.finish()
        await asyncio.wait_for(first.wait_for_playout(), timeout=2)
        assert replies(session.history) == expected
        assert f"played_chars={sum(map(len, expected))} " in caplog.text
        if interrupted:
            assert f"played_ms={playback_position * 1000:.1f} " in caplog.text

        second = session.generate_reply(user_input="请继续")
        await asyncio.wait_for(output.flushed.wait(), timeout=2)
        assert replies(reply_contexts[-1]) == expected
        assert reply_contexts[-1].items[-1].text_content == "请继续"
        # 第二次打断的播放位置是独立的，不能把上一轮进度计入本轮。
        output.playback_position = 0.0
        second.interrupt()
        await asyncio.wait_for(second.wait_for_playout(), timeout=2)
        assert replies(session.history) == expected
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
    monkeypatch.setattr(providers, "build_stt", lambda *args: None)
    monkeypatch.setattr(providers, "build_tts", lambda *args, **kwargs: engine)
    session = pipeline.create_agent_session(
        vad_instance=detector, env={"DASHSCOPE_API_KEY": "test"}
    )
    session.output.audio = output
    try:
        await session.start(agent=TestAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output))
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
