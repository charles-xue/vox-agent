"""使用百炼事件序列、真实 LiveKit 流和内存音频出口验证双向合成。"""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
from livekit import agents
from livekit.agents import llm
from livekit.agents.types import USERDATA_TIMED_TRANSCRIPT
from livekit.agents.voice import io
import pytest

from voice_agent.cosyvoice import CosyVoiceSegment, CosyVoiceTTS
from voice_agent.pipeline_factory import build_llm, build_tts
from voice_agent.playback import PLAYBACK_SEGMENT
from voice_agent.speech_agent import SpeechAgent


def word(text, index, start, end):
    return dict(text=text, begin_index=index, end_index=index + len(text),
                begin_time=start, end_time=end)


def event(kind, index, original, words):
    return dict(type=f"sentence-{kind}", original_text=original,
                sentence=dict(index=index, words=words))


def test_repeated_and_revised_words_use_task_time_and_sentence_boundaries():
    segment = CosyVoiceSegment()
    segment.text = "您好。总价是199元。请问"
    first = word("您", 0, 20, 100)
    segment.update(event("begin", 0, "您好。", [first]), 0)
    segment.update(event("synthesis", 0, None, [first, word("好", 1, 100, 180)]), .1)
    assert segment.played_prefix(.18) == "您好"
    segment.update(event("synthesis", 0, None, [word("好", 1, 100, 210)]), .2)
    assert segment.played_prefix(.18) == "您"
    segment.update(event("end", 0, "您好。", []), .3)
    assert segment.played_prefix(.3) == "您好。"

    words = [word("总价是", 3, 320, 580), word("一", 6, 580, 680), word("百", 7, 680, 800)]
    segment.update(event("end", 1, "总价是199元。", words), 1.2)
    segment.update(event("end", 1, "总价是199元。", words), 1.2)
    assert segment.played_prefix(.57) == "您好。"
    assert segment.played_prefix(.81) == "您好。总价是"
    assert segment.played_prefix(1.2) == "您好。总价是199元。"
    segment.update(event("begin", 2, "请问", [word("请", 13, 1210, 1300)]), 1.2)
    assert segment.played_prefix(1.3) == "您好。总价是199元。请"


@pytest.mark.parametrize("bad", [
    word("好", 1, 100, None), word("好", 1, 100, 90), word("好", 1, 10, 70),
    word("好", 1, 100, 500), word("好", 2, 100, 150), word("错", 1, 100, 150),
])
def test_invalid_word_cannot_advance_history(bad):
    segment = CosyVoiceSegment()
    segment.text = "您好。还有"
    segment.update(event("end", 0, "您好。", [word("您", 0, 0, 100), bad]), .2)
    assert segment.played_prefix(.19) == "您"
    segment.update(event("end", 1, "还有", []), .4)
    assert segment.played_prefix(.39) == "您好。"
    assert segment.played_prefix(.4) == segment.text


@pytest.mark.parametrize("price", ["199", "1,299.50"])
def test_literal_digits_do_not_commit_a_partial_price(price):
    segment = CosyVoiceSegment()
    segment.text = price + "元"
    words = [word(ch, i, 100 * i, 100 * (i + 1)) for i, ch in enumerate(segment.text)]
    segment.update(event("begin", 0, segment.text, words), 0)
    assert segment.played_prefix(len(price) / 10 - .01) == ""
    assert segment.played_prefix(len(price) / 10) == price


class Socket:
    def __init__(self):
        self.sent = []
        self.inbound = asyncio.Queue()
        self.cancelled = asyncio.Event()
        self.close = AsyncMock()

    def reply(self, name, output=None, **header):
        data = dict(header=dict(event=name, task_id=self.task_id, **header),
                    payload=dict(output=output))
        self.inbound.put_nowait(aiohttp.WSMessage(aiohttp.WSMsgType.TEXT, json.dumps(data), ""))

    async def receive(self, timeout):
        return await asyncio.wait_for(self.inbound.get(), timeout)

    async def send_json(self, data):
        self.sent.append(data)
        action = data["header"]["action"]
        if action == "run-task":
            self.task_id = data["header"]["task_id"]
            self.reply("task-started")
        elif action == "continue-task":
            index = sum(m["header"]["action"] == action for m in self.sent) - 1
            text = data["payload"]["input"]["text"]
            words = [word("您", 0, 0, 30), word("好", 1, 30, 80)] if not index else []
            self.reply("result-generated", event("begin", index, text, words))
            self.inbound.put_nowait(aiohttp.WSMessage(aiohttp.WSMsgType.BINARY, bytes(4800), ""))
            self.reply("result-generated", event("end", index, text, words))
        elif data["payload"]["input"].get("directive") == "cancel":
            self.cancelled.set()
        else:
            self.reply("task-finished")


def engine_for(*sockets):
    engine = build_tts("dashscope", {"DASHSCOPE_API_KEY": "test"})
    assert isinstance(engine, CosyVoiceTTS)
    engine._session = SimpleNamespace(ws_connect=AsyncMock(side_effect=sockets))
    return engine


async def test_audio_before_second_chunk_without_waiting_for_punctuation():
    socket = Socket()
    engine = engine_for(socket)
    agent = SpeechAgent(instructions="test")
    session = agents.AgentSession(tts=engine)
    session.output.audio = Output()
    received = asyncio.Event()

    async def source():
        yield "您好"
        await received.wait()
        yield "请**稍"
        yield "等**。"

    async def consume():
        frames = []
        async for frame in agent.tts_node(source(), agents.ModelSettings()):
            received.set()
            frames.append(frame)
        return frames

    try:
        await session.start(agent=agent)
        frames = await asyncio.wait_for(consume(), timeout=2)
        assert socket.sent[0]["payload"]["parameters"]["word_timestamp_enabled"] is True
        assert {m["header"]["task_id"] for m in socket.sent} == {socket.task_id}
        actions = [m["header"]["action"] for m in socket.sent]
        assert actions[0] == "run-task" and actions[-1] == "finish-task"
        assert actions[1:-1] == ["continue-task"] * (len(actions) - 2)
        assert len(actions) >= 4
        segment = frames[0].userdata[PLAYBACK_SEGMENT]
        assert all(f.userdata[PLAYBACK_SEGMENT] is segment for f in frames)
        assert segment.complete and segment.text == "您好请稍等。"
        assert segment.played_prefix(.05) == "您"
        assert segment.played_prefix(.15) == "您好"
        words = [w for f in frames for w in f.userdata.get(USERDATA_TIMED_TRANSCRIPT, ())]
        assert [(str(w), w.start_time, w.end_time) for w in words] == [
            ("您", 0, .03), ("好", .03, .08),
        ]
    finally:
        await session.aclose()
        await engine.aclose()


async def test_duplex_preserves_punctuation_and_prices_in_one_task():
    socket = Socket()
    engine = engine_for(socket)
    agent = SpeechAgent(instructions="test")
    session = agents.AgentSession(tts=engine)

    async def source():
        yield "您好，报价1,299.50元。请确认"

    try:
        await session.start(agent=agent)
        frames = [frame async for frame in agent.tts_node(source(), agents.ModelSettings())]
        assert frames
        assert [m["header"]["action"] for m in socket.sent] == [
            "run-task", "continue-task", "continue-task", "continue-task", "finish-task"
        ]
        assert [m["payload"]["input"]["text"] for m in socket.sent[1:-1]] == [
            "您好，", "报价1,299.50元。", "请确认"
        ]
        assert frames[0].userdata[PLAYBACK_SEGMENT].text == "您好，报价1,299.50元。请确认"
    finally:
        await session.aclose()
        await engine.aclose()


async def test_unsupported_voice_retries_without_timestamps_before_audio():
    class Unsupported(Socket):
        async def send_json(self, data):
            self.sent.append(data)
            self.task_id = data["header"]["task_id"]
            self.reply("task-failed", error_message="word_timestamp_enabled not supported")

    unsupported, fallback = Unsupported(), Socket()
    engine = engine_for(unsupported, fallback)
    try:
        options = agents.APIConnectOptions(max_retry=1, retry_interval=0)
        async with engine.stream(conn_options=options) as stream:
            stream.push_text("现在")
            stream.push_text("方便吗？")
            stream.end_input()
            frames = [audio.frame async for audio in stream]
        assert "word_timestamp_enabled" not in fallback.sent[0]["payload"]["parameters"]
        assert sum(f.duration for f in frames) == pytest.approx(.2)
        assert stream.segment.played_prefix(.15) == "现在"
    finally:
        await engine.aclose()


async def test_early_source_failure_stops_receive_and_propagates():
    socket = Socket()
    engine = engine_for(socket)
    session = agents.AgentSession(tts=engine)
    agent = SpeechAgent(instructions="test")
    sent = asyncio.Event()

    async def source():
        yield "您好"
        await sent.wait()
        raise ValueError("source failed")

    try:
        await session.start(agent=agent)
        async with asyncio.timeout(2):
            with pytest.raises(ValueError, match="source failed"):
                async for _ in agent.tts_node(source(), agents.ModelSettings()):
                    sent.set()
        assert socket.cancelled.is_set()
    finally:
        await session.aclose()
        await engine.aclose()


class Output(io.AudioOutput):
    def __init__(self):
        super().__init__(label="test", capabilities=io.AudioOutputCapabilities(pause=True),
                         sample_rate=48_000)
        self.ready = asyncio.Event()
        self.duration = 0

    async def capture_frame(self, frame):
        await super().capture_frame(frame)
        assert frame.sample_rate == self.sample_rate
        self.on_playback_started(created_at=time.time())
        self.duration += frame.duration
        if self.duration >= .06:
            self.ready.set()

    def flush(self):
        super().flush()

    def clear_buffer(self):
        if self.duration:
            self.duration = 0
            self.on_playback_finished(playback_position=.05, interrupted=True)


async def test_barge_in_cancels_both_directions_and_next_turn_gets_played_prefix():
    old, new = Socket(), Socket()
    engine = engine_for(old, new)
    model = build_llm("dashscope", {"DASHSCOPE_API_KEY": "test"})
    session = agents.AgentSession(tts=engine, llm=model, tts_text_transforms=["filter_emoji"])
    output = Output()
    session.output.audio = output
    contexts = []

    class Agent(SpeechAgent):
        async def llm_node(self, chat_ctx, tools, model_settings):
            contexts.append(chat_ctx.copy())
            yield "您好"
            await asyncio.Future()

    try:
        await session.start(agent=Agent(instructions="test"))
        for socket in [old, new]:
            output.ready.clear()
            output.duration = 0
            handle = session.generate_reply(user_input="请继续")
            await asyncio.wait_for(output.ready.wait(), timeout=2)
            handle.interrupt()
            await asyncio.wait_for(handle.wait_for_playout(), timeout=2)
            await asyncio.wait_for(socket.cancelled.wait(), timeout=2)
            finishes = [m["payload"]["input"] for m in socket.sent
                        if m["header"]["action"] == "finish-task"]
            assert finishes == [{"directive": "cancel"}]
        assert old.task_id != new.task_id
        assert [item.text_content for item in contexts[1].items
                if isinstance(item, llm.ChatMessage) and item.role == "assistant"] == ["您"]
    finally:
        await session.aclose()
        await engine.aclose()
