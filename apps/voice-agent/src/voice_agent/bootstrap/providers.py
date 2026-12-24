"""根据配置创建各供应商的 ASR、LLM、TTS 与本地 VAD。"""

import os
from typing import Mapping

from livekit.agents import llm, stt, tts, vad
from livekit.plugins import aliyun, cartesia, deepgram, openai, silero, volcengine

from voice_agent.bootstrap.settings import (
    env_float, env_str, normalize_provider, require_env, resolve_pipeline_config,
)
from voice_agent.infrastructure.tts.cosyvoice.engine import CosyVoiceTTS


def load_vad(env: Mapping[str, str] | None = None) -> vad.VAD:
    """加载本地 CPU 版 Silero VAD，以低延迟检测句尾。"""
    cfg = resolve_pipeline_config(env)
    return silero.VAD.load(
        min_speech_duration=cfg.vad_min_speech_duration,
        min_silence_duration=cfg.vad_min_silence_duration,
        activation_threshold=cfg.vad_activation_threshold,
        force_cpu=True,
    )


def build_stt(provider: str, env: Mapping[str, str] | None = None) -> stt.STT:
    """为选定供应商创建流式 ASR 适配器。"""
    source = env if env is not None else os.environ
    normalized = normalize_provider(provider)

    if normalized == "dashscope":
        api_key = require_env(source, ("DASHSCOPE_API_KEY",), "DashScope STT")
        model = env_str(source, "VOICE_AGENT_STT_MODEL", "paraformer-realtime-v2")
        language = env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh")
        return aliyun.STT(
            api_key=api_key,
            model=model or "paraformer-realtime-v2",
            language=language or "zh",
            interim_results=True,
            max_sentence_silence=300,
        )

    if normalized == "volcengine":
        app_id = require_env(
            source, ("VOLCENGINE_STT_APP_ID", "VOLCENGINE_APP_ID"), "Volcengine STT"
        )
        access_token = require_env(
            source,
            ("VOLCENGINE_STT_ACCESS_TOKEN", "VOLCENGINE_ACCESS_TOKEN"),
            "Volcengine STT",
        )
        resource_id = env_str(source, "VOLCENGINE_STT_RESOURCE_ID")
        model_name = env_str(source, "VOICE_AGENT_STT_MODEL", "bigmodel") or "bigmodel"
        return volcengine.STT(
            app_id=app_id,
            access_token=access_token,
            resource_id=resource_id,
            model_name=model_name,
            interim_results=True,
            end_window_size=300,
        )

    if normalized == "deepgram":
        api_key = require_env(source, ("DEEPGRAM_API_KEY",), "Deepgram STT")
        model = env_str(source, "VOICE_AGENT_STT_MODEL", "nova-3") or "nova-3"
        language = env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh-CN") or "zh-CN"
        return deepgram.STT(
            api_key=api_key,
            model=model,
            language=language,
            interim_results=True,
            no_delay=True,
            endpointing_ms=25,
        )

    if normalized == "openai":
        api_key = require_env(source, ("OPENAI_API_KEY",), "OpenAI STT")
        base_url = env_str(source, "OPENAI_BASE_URL")
        model = (
            env_str(source, "VOICE_AGENT_STT_MODEL", "gpt-4o-mini-transcribe")
            or "gpt-4o-mini-transcribe"
        )
        language = env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh") or "zh"
        kwargs: dict[str, object] = {
            "api_key": api_key,
            "model": model,
            "language": language,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return openai.STT(**kwargs)  # type: ignore[arg-type]

    raise ValueError(
        f"Unsupported VOICE_AGENT_STT_PROVIDER={provider!r}. "
        "Supported: dashscope, volcengine, deepgram, openai"
    )


def build_llm(provider: str, env: Mapping[str, str] | None = None) -> llm.LLM:
    """为选定供应商创建流式 LLM 适配器。"""
    source = env if env is not None else os.environ
    normalized = normalize_provider(provider)
    temperature = env_float(source, "VOICE_AGENT_LLM_TEMPERATURE", 0.6)

    if normalized == "dashscope":
        api_key = require_env(source, ("DASHSCOPE_API_KEY",), "DashScope LLM")
        model = env_str(source, "VOICE_AGENT_LLM_MODEL", "qwen-flash") or "qwen-flash"
        return aliyun.LLM(
            api_key=api_key,
            model=model,
            temperature=temperature,
        )

    if normalized == "volcengine":
        api_key = require_env(source, ("VOLCENGINE_LLM_API_KEY",), "Volcengine LLM")
        base_url = (
            env_str(
                source,
                "VOLCENGINE_LLM_BASE_URL",
                "https://ark.cn-beijing.volces.com/api/v3/",
            )
            or "https://ark.cn-beijing.volces.com/api/v3/"
        )
        model = (
            env_str(source, "VOICE_AGENT_LLM_MODEL", "doubao-seed-2-0-lite-260215")
            or "doubao-seed-2-0-lite-260215"
        )
        return volcengine.LLM(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
        )

    if normalized == "openai":
        api_key = require_env(source, ("OPENAI_API_KEY",), "OpenAI-compatible LLM")
        base_url = env_str(source, "OPENAI_BASE_URL")
        model = env_str(source, "VOICE_AGENT_LLM_MODEL", "gpt-4o-mini") or "gpt-4o-mini"
        kwargs: dict[str, object] = {
            "api_key": api_key,
            "model": model,
            "temperature": temperature,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return openai.LLM(**kwargs)  # type: ignore[arg-type]

    raise ValueError(
        f"Unsupported VOICE_AGENT_LLM_PROVIDER={provider!r}. "
        "Supported: dashscope, volcengine, openai"
    )


def build_tts(
    provider: str,
    env: Mapping[str, str] | None = None,
    *,
    voice_override: str | None = None,
) -> tts.TTS:
    """为选定供应商创建流式 TTS 适配器。"""
    source = env if env is not None else os.environ
    normalized = normalize_provider(provider)
    custom_voice = voice_override.strip() if voice_override and voice_override.strip() else None

    if normalized == "dashscope":
        api_key = require_env(source, ("DASHSCOPE_API_KEY",), "DashScope TTS")
        model = env_str(source, "VOICE_AGENT_TTS_MODEL", "cosyvoice-v3-flash") or "cosyvoice-v3-flash"
        voice = (
            custom_voice
            or env_str(source, "VOICE_AGENT_TTS_VOICE", "longanyang")
            or "longanyang"
        )
        engine = CosyVoiceTTS if model.startswith("cosyvoice-") else aliyun.TTS
        return engine(
            api_key=api_key,
            model=model,
            voice=voice,
        )

    if normalized == "volcengine":
        app_id = require_env(
            source, ("VOLCENGINE_TTS_APP_ID", "VOLCENGINE_APP_ID"), "Volcengine TTS"
        )
        access_token = require_env(
            source,
            ("VOLCENGINE_TTS_ACCESS_TOKEN", "VOLCENGINE_ACCESS_TOKEN"),
            "Volcengine TTS",
        )
        resource_id = env_str(source, "VOLCENGINE_TTS_RESOURCE_ID")
        voice = (
            custom_voice
            or env_str(source, "VOICE_AGENT_TTS_VOICE", "zh_female_xiaohe_uranus_bigtts")
            or "zh_female_xiaohe_uranus_bigtts"
        )
        return volcengine.TTS(
            app_id=app_id,
            access_token=access_token,
            resource_id=resource_id,
            voice=voice,
            sample_rate=24000,
        )

    if normalized == "cartesia":
        api_key = require_env(source, ("CARTESIA_API_KEY",), "Cartesia TTS")
        model = env_str(source, "VOICE_AGENT_TTS_MODEL", "sonic-3") or "sonic-3"
        language = env_str(source, "VOICE_AGENT_TTS_LANGUAGE", "zh") or "zh"
        voice = custom_voice or env_str(source, "VOICE_AGENT_TTS_VOICE")
        kwargs: dict[str, object] = {
            "api_key": api_key,
            "model": model,
            "language": language,
        }
        if voice:
            kwargs["voice"] = voice
        return cartesia.TTS(**kwargs)  # type: ignore[arg-type]

    if normalized == "deepgram":
        api_key = require_env(source, ("DEEPGRAM_API_KEY",), "Deepgram TTS")
        model = (
            custom_voice
            or env_str(source, "VOICE_AGENT_TTS_MODEL", "aura-2-andromeda-en")
            or "aura-2-andromeda-en"
        )
        return deepgram.TTS(
            api_key=api_key,
            model=model,
        )

    if normalized == "openai":
        api_key = require_env(source, ("OPENAI_API_KEY",), "OpenAI TTS")
        base_url = env_str(source, "OPENAI_BASE_URL")
        model = (
            env_str(source, "VOICE_AGENT_TTS_MODEL", "gpt-4o-mini-tts")
            or "gpt-4o-mini-tts"
        )
        voice = custom_voice or env_str(source, "VOICE_AGENT_TTS_VOICE", "alloy") or "alloy"
        kwargs_oa: dict[str, object] = {
            "api_key": api_key,
            "model": model,
            "voice": voice,
        }
        if base_url:
            kwargs_oa["base_url"] = base_url
        return openai.TTS(**kwargs_oa)  # type: ignore[arg-type]

    raise ValueError(
        f"Unsupported VOICE_AGENT_TTS_PROVIDER={provider!r}. "
        "Supported: dashscope, volcengine, cartesia, deepgram, openai"
    )
