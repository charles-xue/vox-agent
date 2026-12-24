"""绑定 Worker 回调，按房间创建独立的会话与语音代理。"""

import logging
import os

from livekit import agents
from livekit.agents import vad

from voice_agent.application.session.start_session import start_session
from voice_agent.bootstrap.pipeline import create_agent_session
from voice_agent.bootstrap.providers import load_vad
from voice_agent.bootstrap.settings import DEFAULT_LIVEKIT_WS_URL
from voice_agent.bootstrap.synthesis import synthesize, wrap_output
from voice_agent.infrastructure.livekit.session import LiveKitSession
from voice_agent.infrastructure.observability.telemetry import (
    attach_session_telemetry,
    log_metadata_parsed,
    log_room_joined,
)
from voice_agent.interfaces.livekit.entrypoint import join_room
from voice_agent.interfaces.livekit.speech_agent import SpeechAgent

logger = logging.getLogger(__name__)


def prewarm(proc: agents.JobProcess) -> None:
    """在 Worker 进程中预加载本地 CPU 版 Silero VAD，缩短入房耗时。"""
    proc.userdata["vad"] = load_vad()
    logger.info("[Prewarm] Silero VAD 模型预热完成")


async def entrypoint(ctx: agents.JobContext) -> None:
    """连接房间并解析外呼话术，启动全双工语音会话并播报开场白。"""
    room = await join_room(ctx)
    log_room_joined(room_name=room.name, job_id=ctx.job.id, connect_ms=room.connect_ms)
    log_metadata_parsed(room_name=room.name, script=room.script)

    prewarmed_vad = ctx.proc.userdata.get("vad")
    vad_instance = prewarmed_vad if isinstance(prewarmed_vad, vad.VAD) else None
    session = create_agent_session(
        vad_instance=vad_instance,
        voice_override=room.script.voice,
    )
    attach_session_telemetry(session, room_name=room.name)
    agent = SpeechAgent(
        instructions=room.script.system_prompt, synthesize=synthesize, wrap_output=wrap_output,
    )
    await start_session(
        LiveKitSession(ctx, room.name, session, agent),
        room.script,
        wait_for_caller=room.wait_for_caller,
    )


def build_worker_options() -> agents.WorkerOptions:
    """为已配置的 LiveKit WebSocket 地址构建 ``WorkerOptions``。"""
    ws_url = (
        os.environ.get("LIVEKIT_URL", "").strip()
        or os.environ.get("LIVEKIT_WS_URL", "").strip()
        or DEFAULT_LIVEKIT_WS_URL
    )
    return agents.WorkerOptions(
        entrypoint_fnc=entrypoint,
        prewarm_fnc=prewarm,
        ws_url=ws_url,
        api_key=os.environ.get("LIVEKIT_API_KEY") or None,
        api_secret=os.environ.get("LIVEKIT_API_SECRET") or None,
    )
