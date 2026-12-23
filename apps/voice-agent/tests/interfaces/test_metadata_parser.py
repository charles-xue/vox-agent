"""LiveKit 房间元数据解析和默认值回退的单元测试。"""

from __future__ import annotations

import json
import logging

import pytest

from voice_agent.domain.conversation.call_script import DEFAULT_GREETING, DEFAULT_SYSTEM_PROMPT
from voice_agent.interfaces.livekit.metadata_parser import parse_room_metadata


def test_parse_valid_room_metadata(caplog: pytest.LogCaptureFixture) -> None:
    raw = json.dumps(
        {
            "systemPrompt": "你是一名快递派送确认专员，请确认收件时间。",
            "greeting": "您好，您有一个顺丰包裹即将派送，请问今天在家吗？",
            "voice": "longyingmu_v3",
        },
        ensure_ascii=False,
    )
    with caplog.at_level(logging.WARNING):
        script = parse_room_metadata(raw)

    assert script.system_prompt == "你是一名快递派送确认专员，请确认收件时间。"
    assert script.greeting == "您好，您有一个顺丰包裹即将派送，请问今天在家吗？"
    assert script.voice == "longyingmu_v3"
    assert script.used_fallback is False
    assert caplog.records == []


def test_parse_optional_voice_blank_or_invalid(caplog: pytest.LogCaptureFixture) -> None:
    raw_blank = json.dumps(
        {"systemPrompt": "提示词", "greeting": "问候语", "voice": "   "},
        ensure_ascii=False,
    )
    script_blank = parse_room_metadata(raw_blank)
    assert script_blank.voice is None
    assert script_blank.used_fallback is False

    raw_bad = json.dumps(
        {"systemPrompt": "提示词", "greeting": "问候语", "voice": 123},
        ensure_ascii=False,
    )
    with caplog.at_level(logging.WARNING):
        script_bad = parse_room_metadata(raw_bad)
    assert script_bad.voice is None
    assert any("voice" in rec.message for rec in caplog.records)


@pytest.mark.parametrize("empty_value", ["", "   \n\t ", None])
def test_parse_empty_room_metadata_falls_back(
    empty_value: str | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        script = parse_room_metadata(empty_value)

    assert script.system_prompt == DEFAULT_SYSTEM_PROMPT
    assert script.greeting == DEFAULT_GREETING
    assert script.used_fallback is True
    assert any("empty" in rec.message for rec in caplog.records)


@pytest.mark.parametrize(
    "corrupted_json",
    [
        "{invalid-json",
        '{"systemPrompt": "未闭合字符串}',
        "not json at all",
    ],
)
def test_parse_corrupted_json_falls_back(
    corrupted_json: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        script = parse_room_metadata(corrupted_json)

    assert script.system_prompt == DEFAULT_SYSTEM_PROMPT
    assert script.greeting == DEFAULT_GREETING
    assert script.used_fallback is True
    assert any("invalid JSON" in rec.message for rec in caplog.records)


def test_parse_non_object_json_falls_back(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        script = parse_room_metadata('["unexpected", "array"]')

    assert script.system_prompt == DEFAULT_SYSTEM_PROMPT
    assert script.greeting == DEFAULT_GREETING
    assert script.used_fallback is True
    assert any("must be an object" in rec.message for rec in caplog.records)


def test_parse_missing_or_blank_fields_falls_back_per_field(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw = json.dumps(
        {"systemPrompt": "自定义客服提示词", "greeting": "   "},
        ensure_ascii=False,
    )
    with caplog.at_level(logging.WARNING):
        script = parse_room_metadata(raw)

    assert script.system_prompt == "自定义客服提示词"
    assert script.greeting == DEFAULT_GREETING
    assert script.used_fallback is True
    assert len(caplog.records) == 1
    assert "greeting" in caplog.records[0].message
