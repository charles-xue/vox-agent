"""解析房间元数据并定义默认话术。"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = "你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。"
DEFAULT_GREETING = "您好，我是智能语音助手，请问现在方便通话吗？"


@dataclass(frozen=True, slots=True)
class CallScript:
    """从 LiveKit 房间元数据解析出的通话话术。"""

    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    greeting: str = DEFAULT_GREETING
    voice: str | None = None
    used_fallback: bool = False


def parse_room_metadata(raw_metadata: str | None) -> CallScript:
    """将 LiveKit 房间元数据 JSON 解析为 ``CallScript``。

    当 ``raw_metadata`` 为空、JSON 格式无效、根节点不是对象，或
    ``systemPrompt``、``greeting`` 缺失或不是有效的非空白字符串时，
    使用内置默认值并记录 ``WARNING`` 日志。
    """
    if raw_metadata is None or not raw_metadata.strip():
        logger.warning(
            "Room metadata is empty; falling back to default call script."
        )
        return CallScript(used_fallback=True)

    try:
        payload = json.loads(raw_metadata)
    except json.JSONDecodeError as exc:
        logger.warning(
            "Room metadata is invalid JSON (%s); falling back to default call script.",
            exc,
        )
        return CallScript(used_fallback=True)

    if not isinstance(payload, dict):
        logger.warning(
            "Room metadata JSON root must be an object (got %s); falling back to default call script.",
            type(payload).__name__,
        )
        return CallScript(used_fallback=True)

    used_fallback = False

    raw_prompt = payload.get("systemPrompt")
    if isinstance(raw_prompt, str) and raw_prompt.strip():
        system_prompt = raw_prompt.strip()
    else:
        logger.warning(
            "Room metadata missing valid 'systemPrompt'; falling back to default systemPrompt."
        )
        system_prompt = DEFAULT_SYSTEM_PROMPT
        used_fallback = True

    raw_greeting = payload.get("greeting")
    if isinstance(raw_greeting, str) and raw_greeting.strip():
        greeting = raw_greeting.strip()
    else:
        logger.warning(
            "Room metadata missing valid 'greeting'; falling back to default greeting."
        )
        greeting = DEFAULT_GREETING
        used_fallback = True

    raw_voice = payload.get("voice")
    if raw_voice is None:
        voice = None
    elif isinstance(raw_voice, str):
        voice = raw_voice.strip() or None
    else:
        logger.warning(
            "Room metadata 'voice' must be a string (got %s); ignoring custom voice.",
            type(raw_voice).__name__,
        )
        voice = None

    return CallScript(
        system_prompt=system_prompt,
        greeting=greeting,
        voice=voice,
        used_fallback=used_fallback,
    )
