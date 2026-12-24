"""组装 LiveKit 会话，集中设置轮次检测与打断策略。"""

import logging
import os
from typing import Mapping

from livekit import agents
from livekit.agents import vad

from voice_agent.bootstrap import providers
from voice_agent.bootstrap.settings import resolve_pipeline_config

logger = logging.getLogger(__name__)


def create_agent_session(
    *,
    vad_instance: vad.VAD | None = None,
    voice_override: str | None = None,
    env: Mapping[str, str] | None = None,
) -> agents.AgentSession:
    """创建支持插话打断的全双工 ``AgentSession``。"""
    cfg = resolve_pipeline_config(env)
    resolved_vad = vad_instance if vad_instance is not None else providers.load_vad(env)
    stt_engine = providers.build_stt(cfg.stt_provider, env)
    llm_engine = providers.build_llm(cfg.llm_provider, env)
    tts_engine = providers.build_tts(cfg.tts_provider, env, voice_override=voice_override)

    logger.info(
        "[pipeline] Assembled voice pipeline: vad=silero(min_silence=%.2fs) "
        "stt=%s(%s) llm=%s(%s) tts=%s(%s, voice=%s) barge_in=enabled",
        cfg.vad_min_silence_duration,
        cfg.stt_provider,
        getattr(stt_engine, "model", "default"),
        cfg.llm_provider,
        getattr(llm_engine, "model", "default"),
        cfg.tts_provider,
        getattr(tts_engine, "model", "default"),
        voice_override or (env if env is not None else os.environ).get("VOICE_AGENT_TTS_VOICE") or "default",
    )

    turn_handling: agents.TurnHandlingOptions = {
        "endpointing": {
            "mode": "fixed",
            "min_delay": cfg.min_endpointing_delay,
            "max_delay": cfg.max_endpointing_delay,
        },
        "interruption": {
            "enabled": True,
            "mode": "vad",
            "min_duration": cfg.min_interruption_duration,
            "min_words": cfg.min_interruption_words,
            "resume_false_interruption": False,
        },
    }

    return agents.AgentSession(
        vad=resolved_vad,
        stt=stt_engine,
        llm=llm_engine,
        tts=tts_engine,
        turn_handling=turn_handling,
        # 合成适配器根据合成方式选择流式或逐段 Markdown 过滤。
        tts_text_transforms=["filter_emoji"],
        # 让 VAD 插话检测从开场白的第一帧就开始生效。
        aec_warmup_duration=None,
    )
