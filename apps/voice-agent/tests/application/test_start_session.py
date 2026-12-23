"""会话入口可以脱离 LiveKit 执行。"""

import pytest

from voice_agent.application.session.start_session import start_session
from voice_agent.domain.conversation.call_script import CallScript


@pytest.mark.parametrize(("wait", "greeting", "expected"), [
    (True, "您好", ["start", "ready", ("您好", True)]),
    (False, "您好", ["start", ("您好", True)]),
    (True, "", ["start", "ready"]),
])
async def test_start_order(wait, greeting, expected):
    events = []

    class Session:
        async def start(self):
            events.append("start")

        async def wait_for_caller(self):
            events.append("ready")

        def say(self, text, *, allow_interruptions):
            events.append((text, allow_interruptions))

    await start_session(Session(), CallScript(greeting=greeting), wait_for_caller=wait)
    assert events == expected
