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

from voice_agent.bootstrap.providers import build_llm, build_tts
from voice_agent.bootstrap.synthesis import synthesize, wrap_output
from voice_agent.domain.speech.numbers import NumberBuffer
from voice_agent.domain.speech.pronunciation import SpeechScript
from voice_agent.infrastructure.livekit.audio_output import PLAYBACK_SEGMENT
from voice_agent.infrastructure.tts.cosyvoice.engine import CosyVoiceTTS
from voice_agent.infrastructure.tts.cosyvoice.events import CosyVoiceSegment
from voice_agent.interfaces.livekit.speech_agent import SpeechAgent


def word(text, index, start, end):
    return dict(text=text, begin_index=index, end_index=index + len(text),
                begin_time=start, end_time=end)


def event(kind, index, original, words):
    return dict(type=f"sentence-{kind}", original_text=original,
                sentence=dict(index=index, words=words))


def test_repeated_and_revised_words_use_task_time_and_sentence_boundaries(caplog):
    caplog.set_level("INFO", logger="voice_agent.infrastructure.tts.cosyvoice.events")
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
    assert "[TTS] CosyVoice sentence=0 aligned_words=2 end_ms=300.0" in caplog.text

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
    assert segment.played_prefix(len(price) / 10) == ""
    assert segment.played_prefix((len(price) + 1) / 10) == price + "元"


def test_punctuation_alone_does_not_advance_playback():
    segment = CosyVoiceSegment()
    segment.text = "地址，时间。"
    words = [word(ch, i, i * 100, (i + 1) * 100) for i, ch in enumerate(segment.text)]
    segment.update(event("end", 0, segment.text, words), .7)
    assert segment.played_prefix(.299) == "地址"
    assert segment.played_prefix(.3) == "地址"
    assert segment.played_prefix(.4) == "地址，时"
    assert segment.played_prefix(.6) == "地址，时间"
    assert segment.played_prefix(.7) == "地址，时间。"


@pytest.mark.parametrize("gap", [0, 1])
def test_omitted_commas_and_equivalent_building_number_keep_later_words(gap):
    segment = CosyVoiceSegment()
    segment.text = "花园3栋，维修空调，预约时间为明天。"
    words = [word("花园", 0, 0, 100), word("三", 2, 100, 170), word("栋", 3, 170, 230),
             word("维修空调", 4 + gap, 250, 500), word("预约时间", 8 + 2 * gap, 600, 800)]
    segment.update(event("begin", 0, segment.text, words), .9)
    assert segment.played_prefix(.17) == "花园"
    assert segment.played_prefix(.23) == "花园3栋"
    assert segment.played_prefix(.8) == "花园3栋，维修空调，预约时间"


@pytest.mark.parametrize("value", [
    "三千五百九十九元", "十元零五分", "一千二百九十九元五角", "十四点三十分",
    "两点半", "14:30", "2026-12-22", "400-888-6666", "3.5%",
])
def test_raw_expressions_have_only_one_commit_boundary(value):
    segment = CosyVoiceSegment()
    segment.text = f"确认{value}后继续"
    words = [word(ch, i, i * 100, (i + 1) * 100) for i, ch in enumerate(segment.text)]
    segment.update(event("begin", 0, segment.text, words), 0)
    for pos in range(2, 2 + len(value)):
        assert segment.played_prefix(pos / 10) == "确认"
    assert segment.played_prefix((len(value) + 2) / 10) == "确认" + value
    assert segment.played_prefix((len(value) + 3) / 10) == "确认" + value + "后"


def test_converted_amount_and_time_return_source_words_and_played_prefix():
    script = SpeechScript()
    source = "报价3599元，预计14:30到达。"
    spoken = script.append(NumberBuffer().feed(source, 0))
    segment = CosyVoiceSegment(script)
    segment.append_spoken(spoken)
    words = [word(ch, i, i * 100, (i + 1) * 100) for i, ch in enumerate(spoken[:-1])]
    segment.update(event("begin", 0, spoken, words), 0)
    assert segment.played_prefix(0) == ""
    assert segment.played_prefix(.9) == "报价"
    assert segment.played_prefix(1.0) == "报价3599元"
    assert segment.played_prefix(1.8) == "报价3599元，预计"
    assert segment.played_prefix(2.0) == "报价3599元，预计14:30到"
    aligned = segment.update(event("end", 0, spoken, words), 2.2)
    assert segment.played_prefix(2.2) == source
    assert "".join(aligned) == source[:-1]
    assert [(str(w), w.start_time, w.end_time) for w in aligned if str(w)[0].isdigit()] == [
        ("3599元", .2, 1.0), ("14:30", 1.3, 1.9),
    ]


def test_only_sent_text_is_visible_even_if_future_phrases_are_registered():
    script = SpeechScript()
    buffer = NumberBuffer()
    first = script.append(buffer.feed("花园3栋，", 0))
    second = script.append(buffer.feed("预约时间为14:30。", .01))
    segment = CosyVoiceSegment(script)
    segment.append_spoken(first)
    assert segment.text == "花园3栋，"
    segment.update(event("end", 0, first, []), .5)
    segment.append_spoken(second)
    segment.update(event("end", 1, second, []), 1.5)
    assert segment.played_prefix(1.49) == "花园3栋"
    assert segment.played_prefix(1.5) == "花园3栋，预约时间为14:30。"


def test_timeout_then_continuation_across_sentence_ends_never_exposes_a_partial_price():
    buffer = NumberBuffer()
    script = SpeechScript()
    segment = CosyVoiceSegment(script)
    first = script.append(buffer.feed("报价35", 0)) + script.append(buffer.feed("", .08))
    segment.append_spoken(first)
    words = [word("报价", 0, 0, 100), word("35", 2, 100, 200)]
    aligned = segment.update(event("end", 0, first, words), .25)
    assert "".join(aligned) == "报价"
    assert segment.played_prefix(.25) == "报价"

    second = script.append(buffer.feed("99元，明天", .1))
    segment.append_spoken(second)
    words = [word("99", 0, 250, 350), word("元", 2, 350, 400), word("明天", 4, 450, 600)]
    aligned = segment.update(event("end", 1, second, words), .7)
    assert "".join(aligned) == "3599元，明天"
    assert segment.played_prefix(.25) == segment.played_prefix(.35) == "报价"
    assert segment.played_prefix(.4) == "报价3599元"
    assert segment.played_prefix(.6) == "报价3599元，明天"


@pytest.mark.parametrize("pieces", [
    ["报价三千", "五百九十九元", "五角", "，请确认。"],
    ["报价十元", "零五", "分", "，请确认。"],
    ["时间十四点", "三十", "分", "，请确认。"],
])
def test_chinese_number_still_open_at_provider_sentence_end(pieces):
    script = SpeechScript()
    buffer = NumberBuffer()
    segment = CosyVoiceSegment(script)
    for i, piece in enumerate(pieces):
        segment.append_spoken(script.append(buffer.feed(piece, 0)))
        segment.update(event("end", i, piece, []), (i + 1) / 2)
        if i < 2:
            assert segment.played_prefix((i + 1) / 2) == pieces[0][:2]
    assert segment.played_prefix(1) == pieces[0][:2]
    assert segment.played_prefix(1.5) == "".join(pieces[:3])
    assert segment.played_prefix(2) == "".join(pieces)


def test_uncertain_sentence_blocks_later_words_until_correction():
    segment = CosyVoiceSegment()
    segment.text = "先确认地址。再说时间。"
    segment.update(event("end", 0, "先确认姓名。", []), .6)
    segment.update(event("end", 1, "再说时间。", [word("再说", 0, 650, 780)]), 1.2)
    assert segment.played_prefix(1.2) == ""
    segment.update(event("end", 0, "先确认地址。", []), 1.2)
    assert segment.played_prefix(.59) == ""
    assert segment.played_prefix(.6) == "先确认地址。"
    assert segment.played_prefix(.78) == "先确认地址。再说"
    assert segment.played_prefix(1.2) == segment.text


def test_first_word_inside_price_does_not_retract_previous_full_stop():
    script = SpeechScript()
    segment = CosyVoiceSegment(script)
    segment.append_spoken(script.append(NumberBuffer().feed("确认。3599元，明天。", 0)))
    segment.update(event("end", 0, "确认", []), .1)
    segment.update(event("begin", 1, "三千五百九十九元，明天。", [word("三", 0, 110, 200)]), .2)
    assert segment.played_prefix(.1) == segment.played_prefix(.2) == "确认。"


def test_repeated_words_cannot_jump_over_missing_lexical_evidence():
    segment = CosyVoiceSegment()
    segment.text = "确认确认时间。"
    words = [word("确认", 2, 200, 300), word("时间", 4, 300, 400)]
    segment.update(event("begin", 0, segment.text, words), .4)
    assert segment.played_prefix(.4) == ""
    segment.update(event("synthesis", 0, None, [word("确认", 0, 0, 120)]), .4)
    assert segment.played_prefix(.4) == "确认确认时间"
    segment.update(event("end", 0, None, [word("确认确认", 0, 0, 280)]), .5)
    assert segment.played_prefix(.27) == ""
    assert segment.played_prefix(.4) == "确认确认时间"


def test_decimal_point_cannot_be_dropped_and_unrelated_word_cannot_be_skipped():
    segment = CosyVoiceSegment()
    segment.text = "金额35.99元，明天上门。"
    words = [word("金额", 0, 0, 100), word("3599元", 2, 100, 400), word("明天", 7, 400, 600)]
    segment.update(event("begin", 0, segment.text, words), .7)
    assert segment.played_prefix(.7) == "金额"
    segment.update(event("end", 0, None, []), 1)
    assert segment.played_prefix(.99) == "金额"
    assert segment.played_prefix(1) == segment.text


@pytest.mark.parametrize(("reading", "prefix"), [
    ("三千五百九十九元", "报价3599元，明天"),
    ("三五九九元", "报价3599元，明天"),
    ("三五九元", "报价"),
    ("三千五百九十八元", "报价"),
])
def test_price_reading_requires_exact_value_and_unit(reading, prefix):
    segment = CosyVoiceSegment()
    segment.text = "报价3599元，明天。"
    tokens = "报价" + reading + "明天"
    words = [word(ch, i, i * 50, i * 50 + 50) for i, ch in enumerate(tokens)]
    segment.update(event("end", 0, "报价3599元明天", words), 1)
    assert segment.played_prefix(.9) == prefix
    assert segment.played_prefix(1) == segment.text


def test_original_spelling_in_words_after_normalization_and_zero_duration_comma():
    source = "花园3栋，预约时间为明天。"
    script = SpeechScript()
    segment = CosyVoiceSegment(script)
    segment.append_spoken(script.append(NumberBuffer().feed(source, 0)))
    words = [word("花园", 0, 0, 100), word("3", 2, 100, 180), word("栋", 3, 180, 240),
             word("，", 4, 240, 240), word("预约时间", 5, 250, 600)]
    segment.update(event("begin", 0, source, words), .7)
    assert segment.played_prefix(.18) == "花园"
    assert segment.played_prefix(.24) == "花园3栋"
    assert segment.played_prefix(.6) == "花园3栋，预约时间"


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

    def words_for(self, index, text):
        return [word("您", 0, 0, 30), word("好", 1, 30, 80)] if not index else []

    async def send_json(self, data):
        self.sent.append(data)
        action = data["header"]["action"]
        if action == "run-task":
            self.task_id = data["header"]["task_id"]
            self.reply("task-started")
        elif action == "continue-task":
            index = sum(m["header"]["action"] == action for m in self.sent) - 1
            text = data["payload"]["input"]["text"]
            words = self.words_for(index, text)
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
    agent = SpeechAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output)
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
    agent = SpeechAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output)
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
            "您好，", "报价一千二百九十九元五角。", "请确认"
        ]
        assert frames[0].userdata[PLAYBACK_SEGMENT].text == "您好，报价1,299.50元。请确认"
    finally:
        await session.aclose()
        await engine.aclose()


async def test_duplex_sends_prefix_before_price_and_reassembles_split_numbers():
    socket = Socket()
    engine = engine_for(socket)
    agent = SpeechAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output)
    session = agents.AgentSession(tts=engine)
    heard = asyncio.Event()

    async def source():
        yield "报价3"
        await heard.wait()
        yield "59"
        yield "9元，预计14:"
        yield "30到达。"

    try:
        await session.start(agent=agent)
        async with asyncio.timeout(2):
            async for frame in agent.tts_node(source(), agents.ModelSettings()):
                if not heard.is_set():
                    assert frame.userdata[PLAYBACK_SEGMENT].text == "报价"
                    heard.set()
        assert heard.is_set()
        assert [m["payload"]["input"]["text"] for m in socket.sent[1:-1]] == [
            "报价", "三千五百九十九元，", "预计", "十四点三十分到达。",
        ]
        assert frame.userdata[PLAYBACK_SEGMENT].text == "报价3599元，预计14:30到达。"
        assert {m["header"]["task_id"] for m in socket.sent} == {socket.task_id}
        assert socket.sent[-1]["header"]["action"] == "finish-task"
    finally:
        await session.aclose()
        await engine.aclose()


@pytest.mark.parametrize("suffix", ["方便吗？", "报价3599元。"])
async def test_unsupported_voice_retries_without_timestamps_before_audio(suffix):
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
            stream.push_parts(NumberBuffer().feed(suffix, 0))
            stream.end_input()
            frames = [audio.frame async for audio in stream]
        assert "word_timestamp_enabled" not in fallback.sent[0]["payload"]["parameters"]
        assert sum(f.duration for f in frames) == pytest.approx(.2)
        assert stream.segment.played_prefix(.15) == "现在"
        assert stream.segment.played_prefix(.2) == "现在" + suffix
        expected = "方便吗？" if suffix == "方便吗？" else "报价三千五百九十九元。"
        assert [m["payload"]["input"]["text"] for m in fallback.sent[1:-1]] == ["现在", expected]
    finally:
        await engine.aclose()


async def test_early_source_failure_stops_receive_and_propagates():
    socket = Socket()
    engine = engine_for(socket)
    session = agents.AgentSession(tts=engine)
    agent = SpeechAgent(instructions="test", synthesize=synthesize, wrap_output=wrap_output)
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
    def __init__(self, position=.05):
        super().__init__(label="test", capabilities=io.AudioOutputCapabilities(pause=True),
                         sample_rate=48_000)
        self.ready = asyncio.Event()
        self.duration = 0
        self.position = position

    async def capture_frame(self, frame):
        await super().capture_frame(frame)
        assert frame.sample_rate == self.sample_rate
        self.on_playback_started(created_at=time.time())
        self.duration += frame.duration
        if self.duration >= self.position:
            self.ready.set()

    def flush(self):
        super().flush()

    def clear_buffer(self):
        if self.duration:
            self.duration = 0
            self.on_playback_finished(playback_position=self.position, interrupted=True)


@pytest.mark.parametrize(("position", "expected"), [
    (.1, "花园3栋"),
    (.2, "花园3栋，维修空调"),
    (.249, "花园3栋，维修空调"),
    (.25, "花园3栋，维修空调，预约时间"),
])
async def test_llm_reply_preserves_address_and_later_appointment_in_history(position, expected):
    class AppointmentSocket(Socket):
        def words_for(self, index, text):
            if index == 0:
                return [word("花园3栋", 0, 0, 90)]
            if index == 1:
                return [word("维修空调", 0, 100, 190)]
            return [word("预约时间", 0, 200, 250), word("为明天", 4, 250, 290)]

    contexts = []

    class Agent(SpeechAgent):
        async def llm_node(self, chat_ctx, tools, model_settings):
            contexts.append(chat_ctx.copy())
            if len(contexts) == 1:
                yield "花园3栋，维修空调，预约时间为明天。"
                await asyncio.Future()

    socket = AppointmentSocket()
    engine = engine_for(socket)
    model = build_llm("dashscope", {"DASHSCOPE_API_KEY": "test"})
    session = agents.AgentSession(tts=engine, llm=model, tts_text_transforms=["filter_emoji"])
    output = Output(position)
    session.output.audio = output
    try:
        await session.start(agent=Agent(instructions="test", synthesize=synthesize, wrap_output=wrap_output))
        async with asyncio.timeout(3):
            handle = session.generate_reply(user_input="请念出维修单")
            await output.ready.wait()
            handle.interrupt()
            await handle.wait_for_playout()
            await session.generate_reply(user_input="请复述").wait_for_playout()
        assert socket.sent[1]["payload"]["input"]["text"] == "花园三栋，"
        for context in (session.history, contexts[1]):
            assert [item.text_content for item in context.items
                    if isinstance(item, llm.ChatMessage) and item.role == "assistant"] == [expected]
    finally:
        await session.aclose()
        await engine.aclose()


@pytest.mark.parametrize(("heard", "expected"), [
    ("报价三千五", "报价"),
    ("报价三千五百九十九元", "报价3599元"),
    ("报价三千五百九十九元预计十四点", "报价3599元预计"),
    ("报价三千五百九十九元预计十四点三十分到", "报价3599元预计14:30到"),
])
async def test_interrupted_greeting_keeps_source_in_next_llm_input(heard, expected):
    class GreetingSocket(Socket):
        def words_for(self, index, text):
            assert text.startswith(heard)
            return [word(heard, 0, 0, 50), word(text[len(heard):], len(heard), 50, 90)]

    contexts = []

    class Agent(SpeechAgent):
        async def llm_node(self, chat_ctx, tools, model_settings):
            contexts.append(chat_ctx.copy())
            yield ""

    socket = GreetingSocket()
    engine = engine_for(socket)
    model = build_llm("dashscope", {"DASHSCOPE_API_KEY": "test"})
    session = agents.AgentSession(tts=engine, llm=model, tts_text_transforms=["filter_emoji"])
    output = Output()
    session.output.audio = output
    try:
        await session.start(agent=Agent(instructions="test", synthesize=synthesize, wrap_output=wrap_output))
        async with asyncio.timeout(3):
            handle = session.say("报价3599元预计14:30到达。", allow_interruptions=True)
            await output.ready.wait()
            handle.interrupt()
            await handle.wait_for_playout()
            await session.generate_reply(user_input="请复述").wait_for_playout()
        assert socket.sent[1]["payload"]["input"]["text"] == "报价三千五百九十九元预计十四点三十分到达。"
        for context in (session.history, contexts[0]):
            assert [item.text_content for item in context.items
                    if isinstance(item, llm.ChatMessage) and item.role == "assistant"] == [expected]
    finally:
        await session.aclose()
        await engine.aclose()


@pytest.mark.parametrize("reply", ["您好", "您好35"])
async def test_barge_in_cancels_both_directions_and_next_turn_gets_played_prefix(reply):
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
            yield reply
            await asyncio.Future()

    try:
        await session.start(agent=Agent(instructions="test", synthesize=synthesize, wrap_output=wrap_output))
        for socket in [old, new]:
            output.ready.clear()
            output.duration = 0
            handle = session.generate_reply(user_input="请继续")
            await asyncio.wait_for(output.ready.wait(), timeout=2)
            handle.interrupt()
            await asyncio.wait_for(handle.wait_for_playout(), timeout=2)
            await asyncio.wait_for(socket.cancelled.wait(), timeout=2)
            assert [m["payload"]["input"]["text"] for m in socket.sent
                    if m["header"]["action"] == "continue-task"] == ["您好"]
            finishes = [m["payload"]["input"] for m in socket.sent
                        if m["header"]["action"] == "finish-task"]
            assert finishes == [{"directive": "cancel"}]
        assert old.task_id != new.task_id
        assert [item.text_content for item in contexts[1].items
                if isinstance(item, llm.ChatMessage) and item.role == "assistant"] == ["您"]
    finally:
        await session.aclose()
        await engine.aclose()
