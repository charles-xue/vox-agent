"""将 LiveKit 房间任务转换为会话启动参数。"""

from dataclasses import dataclass
import time

from livekit import agents

from voice_agent.domain.conversation.call_script import CallScript
from voice_agent.interfaces.livekit.metadata_parser import parse_room_metadata


@dataclass(frozen=True)
class JoinedRoom:
    name: str
    script: CallScript
    connect_ms: float
    wait_for_caller: bool


async def join_room(ctx: agents.JobContext) -> JoinedRoom:
    started_at = time.monotonic()
    is_fake = ctx.is_fake_job()

    if not is_fake:
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

    room_name = ctx.room.name or ctx.job.room.name or "console"
    connect_ms = (time.monotonic() - started_at) * 1000.0
    script = parse_room_metadata(ctx.room.metadata or ctx.job.room.metadata)
    return JoinedRoom(room_name, script, connect_ms, wait_for_caller=not is_fake)
