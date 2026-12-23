"""协调开场白和主叫就绪顺序。"""

from voice_agent.application.ports.session import Session
from voice_agent.domain.conversation.call_script import CallScript


async def start_session(session: Session, script: CallScript, *, wait_for_caller: bool) -> None:
    await session.start()
    if wait_for_caller:
        await session.wait_for_caller()
    if script.greeting:
        session.say(script.greeting, allow_interruptions=True)
