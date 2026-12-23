"""从真实分块进入识别器，验证中文读法、保留原文和等待超限。"""

import pytest

from voice_agent.domain.speech.pronunciation import SpeechScript
from voice_agent.domain.speech.numbers import NumberBuffer


def render(chunks):
    buffer = NumberBuffer()
    script = SpeechScript()
    spoken = [script.append(buffer.feed(chunk, 0)) for chunk in chunks]
    spoken.append(script.append(buffer.finish()))
    return "".join(spoken), script


@pytest.mark.parametrize(("source", "spoken"), [
    ("报价3599元，预计14:30到达。", "报价三千五百九十九元，预计十四点三十分到达。"),
    ("0元、0.00元、0.5元、0.05元", "零元、零元、五角、五分"),
    ("10.05元、1,299.50元", "十元零五分、一千二百九十九元五角"),
    ("001.01元、11.11元、100.00元", "一元零一分、十一元一角一分、一百元"),
    ("101元、110元、1010元", "一百零一元、一百一十元、一千零一十元"),
    ("10001元、10010元、100000元", "一万零一元、一万零一十元、十万元"),
    ("100000001元、100010000元", "一亿零一元、一亿零一万元"),
    ("1000000000000元", "一万亿元"),
    ("1234567890123456.78元", "一千二百三十四万亿五千六百七十八亿九千零一十二万三千四百五十六元七角八分"),
    ("00:00、9:05、09：10、23:59", "零点整、九点零五分、九点十分、二十三点五十九分"),
    ("2026-12-22和2024年2月29日", "二零二六年十二月二十二日和二零二四年二月二十九日"),
    ("电话400-888-6666，订单号为00123", "电话四零零八八八六六六六，订单号为零零一二三"),
    ("热线：10086。订单号0001", "热线：一零零八六。订单号零零零一"),
    ("0.05%、3.50%、100%", "百分之零点零五、百分之三点五零、百分之一百"),
    ("花园3栋，维修空调", "花园三栋，维修空调"),
])
def test_normalization_is_independent_of_chunking(source, spoken):
    expected, script = render([source])
    assert expected == spoken
    for chunks in [list(source), *([source[:i], "", source[i:]] for i in range(len(source) + 1))]:
        reading, split_script = render(chunks)
        assert reading == spoken
        assert split_script.source == source
        assert all(split_script.source_end(i) == script.source_end(i) for i in range(len(spoken) + 1))


@pytest.mark.parametrize("source", [
    "A320、v1.2.3、00123、编号A00123",
    "25:70、24:00、14:30:01、2026-02-29、2026年13月1日",
    "电话3599元，订单号14:30",
    "12.345元、1,23元、-3599元、3599美元、10公斤",
    "12345678901234567元、12345678901234567栋",
    "三千五百九十九元，十四点三十分",
])
def test_ambiguous_invalid_or_unsupported_text_is_not_rewritten(source):
    for chunks in [[source], list(source)]:
        reading, script = render(chunks)
        assert reading == source == script.source


def test_expired_price_stays_raw_and_next_expression_still_converts():
    buffer = NumberBuffer()
    script = SpeechScript()
    assert script.append(buffer.feed("报价35", 0)) == "报价"
    assert script.append(buffer.feed("", .08)) == "35"
    assert script.append(buffer.feed("99元，明天14:30到达", .1)) == "99元，明天十四点三十分到达"
    assert script.source == "报价3599元，明天14:30到达"


def test_original_indices_are_atomic_even_for_equal_length_readings():
    spoken, script = render(["报价3", "599元，预计14:", "30到3栋。"])
    assert spoken == "报价三千五百九十九元，预计十四点三十分到三栋。"
    for prefix, expected in [
        ("报价三千五", "报价"),
        ("报价三千五百九十九元", "报价3599元"),
        ("报价三千五百九十九元，预计十四点", "报价3599元，预计"),
        ("报价三千五百九十九元，预计十四点三十分到", "报价3599元，预计14:30到"),
        ("报价三千五百九十九元，预计十四点三十分到三", "报价3599元，预计14:30到"),
        (spoken, "报价3599元，预计14:30到3栋。"),
    ]:
        assert spoken.startswith(prefix)
        assert script.source[:script.source_end(len(prefix))] == expected
