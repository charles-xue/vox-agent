"""LiveKit 房间任务入口，负责读取话术并启动会话。"""

from __future__ import annotations

import logging
import time

from livekit import agents
from livekit.agents import room_io, vad

from voice_agent.metadata_parser import parse_room_metadata
from voice_agent.pipeline_factory import create_agent_session, load_vad
from voice_agent.speech_agent import SpeechAgent
from voice_agent.telemetry import (
    attach_session_telemetry,
    log_metadata_parsed,
    log_room_joined,
)

logger = logging.getLogger(__name__)


def prewarm(proc: agents.JobProcess) -> None:
    """在 Worker 进程中预加载本地 CPU 版 Silero VAD，缩短入房耗时。"""
    proc.userdata["vad"] = load_vad()
    logger.info("[Prewarm] Silero VAD 模型预热完成")


async def entrypoint(ctx: agents.JobContext) -> None:
    """连接房间并解析外呼话术，启动全双工语音会话并播报开场白。"""
    started_at = time.monotonic()
    is_fake = ctx.is_fake_job()

    if not is_fake:
        await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)

    room_name = ctx.room.name or ctx.job.room.name or "console"
    connect_ms = (time.monotonic() - started_at) * 1000.0
    log_room_joined(room_name=room_name, job_id=ctx.job.id, connect_ms=connect_ms)

    raw_metadata = ctx.room.metadata or ctx.job.room.metadata
    script = parse_room_metadata(raw_metadata)
    log_metadata_parsed(room_name=room_name, script=script)

    prewarmed_vad = ctx.proc.userdata.get("vad")
    vad_instance = prewarmed_vad if isinstance(prewarmed_vad, vad.VAD) else None
    session = create_agent_session(
        vad_instance=vad_instance,
        voice_override=script.voice,
    )
    attach_session_telemetry(session, room_name=room_name)

    await session.start(
        agent=SpeechAgent(instructions=script.system_prompt),
        room=ctx.room,
        room_options=room_io.RoomOptions(
            text_output=room_io.TextOutputOptions(sync_transcription=True),
            close_on_disconnect=True,
        ),
    )

    if not is_fake:
        participant = await ctx.wait_for_participant()
        logger.info(
            "[Room] 呼叫端参与者已就绪 | room=%s participant=%s",
            room_name,
            participant.identity,
        )

    if script.greeting:
        logger.info(
            "[Greeting] 主动播报开场问候语 | room=%s allow_interruptions=True text=%r",
            room_name,
            script.greeting,
        )
        session.say(script.greeting, allow_interruptions=True)
