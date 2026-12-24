"""使用可控时钟验证数字边界与透传。"""

import pytest

from voice_agent.domain.speech.numbers import NumberBuffer, SpeechPart


def collect(chunks):
    buffer = NumberBuffer()
    parts = [part for chunk in chunks for part in buffer.feed(chunk, 0)]
    return parts + buffer.finish()


@pytest.mark.parametrize(("source", "expected"), [
    ("报价3599元，预计14:30到达。", [("3599元", "money"), ("14:30", "time")]),
    ("1,299.50元和10.05元", [("1,299.50元", "money"), ("10.05元", "money")]),
    ("时间9:05、14：00。", [("9:05", "time"), ("14：00", "time")]),
    ("2026-12-22或2024年2月29日", [("2026-12-22", "date"), ("2024年2月29日", "date")]),
    ("电话是400-888-6666，热线：00123", [("400-888-6666", "phone"), ("00123", "phone")]),
    ("订单号为 00123，接着00123", [("00123", "order"), ("00123", "literal")]),
    ("花园3栋，优惠3.5%", [("3栋", "building"), ("3.5%", "percent")]),
    ("A320和v1.2.3", [("320", "literal"), ("1.2.3", "literal")]),
    ("1,23元和12.345元", [("1,23元", "literal"), ("12.345元", "literal")]),
    ("25:70及2026-02-29", [("25:70", "literal"), ("2026-02-29", "literal")]),
    ("电话3599元，订单号14:30", [("3599元", "literal"), ("14:30", "literal")]),
    ("1,请确认。14:30.", [("1", "literal"), ("14:30", "time")]),
])
def test_split_invariance_and_number_types(source, expected):
    chunks = [[source], list(source)]
    chunks.extend([source[:i], "", source[i:]] for i in range(len(source) + 1))
    for split in chunks:
        parts = collect(split)
        assert "".join(p.text for p in parts) == source
        assert [(p.text, p.kind) for p in parts if p.kind != "text"] == expected, split


def test_text_is_immediate_and_finished_units_do_not_wait_for_more_input():
    buffer = NumberBuffer()
    assert buffer.feed("报价3", 0) == [SpeechPart("报价")]
    assert buffer.feed("59", .01) == []
    assert buffer.feed("9元，预计14:", .02) == [
        SpeechPart("3599元", "money"), SpeechPart("，预计"),
    ]
    assert buffer.feed("30到达。", .03) == [SpeechPart("14:30", "time"), SpeechPart("到达。")]
    assert buffer.deadline is None
    assert buffer.finish() == []


def test_empty_chunks_do_not_reset_idle_timer_and_late_suffix_stays_literal():
    buffer = NumberBuffer()
    assert buffer.feed("35", 0) == []
    assert buffer.feed("", .079) == []
    assert buffer.feed("", .080) == [SpeechPart("35", "passthrough")]
    assert buffer.deadline is None
    assert buffer.feed("9", .10) == [SpeechPart("9", "passthrough")]
    assert buffer.feed("9元，另付5元", .12) == [
        SpeechPart("9元", "passthrough"), SpeechPart("，另付"), SpeechPart("5元", "money")
    ]
    assert buffer.finish() == []


def test_total_timer_is_absolute_and_independent_per_number():
    buffer = NumberBuffer()
    for i, ch in enumerate("1234"):
        assert buffer.feed(ch, i * .06) == []
    assert buffer.feed("5元，6", .200) == [
        SpeechPart("1234", "passthrough"), SpeechPart("5元", "passthrough"), SpeechPart("，"),
    ]
    assert buffer.feed("元", .25) == [SpeechPart("6元", "money")]


def test_length_limit_includes_pending_separator_and_never_reclassifies_tail():
    buffer = NumberBuffer()
    digits = "1" * 31
    assert not buffer.feed(digits, 0)
    assert buffer.feed(".", .01) == [SpeechPart(digits + ".", "passthrough")]
    assert buffer.feed("50元，3栋", .02) == [
        SpeechPart("50元", "passthrough"), SpeechPart("，"), SpeechPart("3栋", "building"),
    ]
    assert collect([digits + "1元"]) == [SpeechPart(digits + "1元", "passthrough")]


def test_at_limit_separator_is_counted_consistently_across_splits():
    source = "订单号" + "1" * 31 + ",请确认"
    for split in ([source], list(source)):
        parts = collect(split)
        assert "".join(p.text for p in parts) == source
        assert {p.kind for p in parts} == {"text", "passthrough"}


def test_finish_settles_trailing_number_only_once():
    buffer = NumberBuffer()
    assert buffer.feed("14:30", 0) == []
    assert buffer.finish() == [SpeechPart("14:30", "time")]
    assert buffer.finish() == []
    assert buffer.deadline is None
