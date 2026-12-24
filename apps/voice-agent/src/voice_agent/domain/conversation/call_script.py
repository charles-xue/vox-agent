"""会话话术及缺省值。"""

from dataclasses import dataclass

DEFAULT_SYSTEM_PROMPT = "你是一名礼貌高效的智能外呼客服，请用简洁自然的口语与用户交流。"
DEFAULT_GREETING = "您好，我是智能语音助手，请问现在方便通话吗？"


@dataclass(frozen=True, slots=True)
class CallScript:
    """本次通话的提示词、问候语和可选音色。"""

    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    greeting: str = DEFAULT_GREETING
    voice: str | None = None
    used_fallback: bool = False
