"""LiveKit 会话与主叫参与者操作。"""

from dataclasses import dataclass
import logging

from livekit import agents
from livekit.agents import room_io

logger = logging.getLogger(__name__)


@dataclass
class LiveKitSession:
    ctx: agents.JobContext
    room_name: str
    session: agents.AgentSession
    agent: agents.Agent

    async def start(self) -> None:
        await self.session.start(
            agent=self.agent,
            room=self.ctx.room,
            room_options=room_io.RoomOptions(
                text_output=room_io.TextOutputOptions(sync_transcription=True),
                close_on_disconnect=True,
            ),
        )

    async def wait_for_caller(self) -> None:
        participant = await self.ctx.wait_for_participant()
        logger.info(
            "[Room] 呼叫端参与者已就绪 | room=%s participant=%s",
            self.room_name, participant.identity,
        )

    def say(self, text: str, *, allow_interruptions: bool) -> None:
        logger.info(
            "[Greeting] 主动播报开场问候语 | room=%s allow_interruptions=%s text=%r",
            self.room_name, allow_interruptions, text,
        )
        self.session.say(text, allow_interruptions=allow_interruptions)
