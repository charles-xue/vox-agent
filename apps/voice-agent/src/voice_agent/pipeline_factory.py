"""组装 VAD、流式 ASR、LLM 和流式 TTS 管道。"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from typing import Mapping

from livekit import agents
from livekit.agents import llm, stt, tts, vad
from livekit.plugins import aliyun, cartesia, deepgram, openai, silero, volcengine

from voice_agent.cosyvoice import CosyVoiceTTS

logger = logging.getLogger(__name__)

_PRESET_MAP: dict[str, tuple[str, str, str]] = {
    "dashscope": ("dashscope", "dashscope", "dashscope"),
    "aliyun": ("dashscope", "dashscope", "dashscope"),
    "volcengine": ("volcengine", "volcengine", "volcengine"),
    "global": ("deepgram", "openai", "cartesia"),
    "deepgram-openai-cartesia": ("deepgram", "openai", "cartesia"),
}
_DEFAULT_MIN_INTERRUPTION_DURATION = 0.2


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    """语音会话解析后的供应商和时延配置。"""

    stt_provider: str
    llm_provider: str
    tts_provider: str
    vad_min_speech_duration: float = 0.05
    vad_min_silence_duration: float = 0.25
    vad_activation_threshold: float = 0.5
    min_endpointing_delay: float = 0.2
    max_endpointing_delay: float = 0.8
    min_interruption_duration: float = _DEFAULT_MIN_INTERRUPTION_DURATION
    min_interruption_words: int = 0


def _env_str(env: Mapping[str, str], key: str, default: str | None = None) -> str | None:
    val = env.get(key)
    if val is None:
        return default
    stripped = val.strip()
    return stripped if stripped else default


def _require_env(env: Mapping[str, str], keys: tuple[str, ...], component: str) -> str:
    for key in keys:
        val = _env_str(env, key)
        if val:
            return val
    joined = " / ".join(keys)
    raise ValueError(f"Missing required environment variable ({joined}) for {component}")


def _env_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = _env_str(env, key)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {key}={raw!r} must be a float") from exc


def _env_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = _env_str(env, key)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {key}={raw!r} must be an integer") from exc


def _normalize_provider(name: str) -> str:
    normalized = name.strip().lower()
    if normalized == "aliyun":
        return "dashscope"
    return normalized


def resolve_pipeline_config(env: Mapping[str, str] | None = None) -> PipelineConfig:
    """从环境变量解析供应商选择和轮次检测参数。"""
    source = env if env is not None else os.environ
    preset_raw = (_env_str(source, "VOICE_AGENT_PROVIDER", "dashscope") or "dashscope").lower()
    if preset_raw not in _PRESET_MAP:
        supported = ", ".join(sorted(_PRESET_MAP))
        raise ValueError(
            f"Unsupported VOICE_AGENT_PROVIDER={preset_raw!r}. Supported presets: {supported}"
        )
    default_stt, default_llm, default_tts = _PRESET_MAP[preset_raw]

    stt_provider = _normalize_provider(
        _env_str(source, "VOICE_AGENT_STT_PROVIDER", default_stt) or default_stt
    )
    llm_provider = _normalize_provider(
        _env_str(source, "VOICE_AGENT_LLM_PROVIDER", default_llm) or default_llm
    )
    tts_provider = _normalize_provider(
        _env_str(source, "VOICE_AGENT_TTS_PROVIDER", default_tts) or default_tts
    )

    return PipelineConfig(
        stt_provider=stt_provider,
        llm_provider=llm_provider,
        tts_provider=tts_provider,
        vad_min_speech_duration=_env_float(source, "VOICE_AGENT_VAD_MIN_SPEECH_DURATION", 0.05),
        vad_min_silence_duration=_env_float(source, "VOICE_AGENT_VAD_MIN_SILENCE_DURATION", 0.25),
        vad_activation_threshold=_env_float(source, "VOICE_AGENT_VAD_ACTIVATION_THRESHOLD", 0.5),
        min_endpointing_delay=_env_float(source, "VOICE_AGENT_MIN_ENDPOINTING_DELAY", 0.2),
        max_endpointing_delay=_env_float(source, "VOICE_AGENT_MAX_ENDPOINTING_DELAY", 0.8),
        min_interruption_duration=_env_float(
            source, "VOICE_AGENT_MIN_INTERRUPTION_DURATION", _DEFAULT_MIN_INTERRUPTION_DURATION
        ),
        min_interruption_words=_env_int(source, "VOICE_AGENT_MIN_INTERRUPTION_WORDS", 0),
    )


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
    normalized = _normalize_provider(provider)

    if normalized == "dashscope":
        api_key = _require_env(source, ("DASHSCOPE_API_KEY",), "DashScope STT")
        model = _env_str(source, "VOICE_AGENT_STT_MODEL", "paraformer-realtime-v2")
        language = _env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh")
        return aliyun.STT(
            api_key=api_key,
            model=model or "paraformer-realtime-v2",
            language=language or "zh",
            interim_results=True,
            max_sentence_silence=300,
        )

    if normalized == "volcengine":
        app_id = _require_env(
            source, ("VOLCENGINE_STT_APP_ID", "VOLCENGINE_APP_ID"), "Volcengine STT"
        )
        access_token = _require_env(
            source,
            ("VOLCENGINE_STT_ACCESS_TOKEN", "VOLCENGINE_ACCESS_TOKEN"),
            "Volcengine STT",
        )
        resource_id = _env_str(source, "VOLCENGINE_STT_RESOURCE_ID")
        model_name = _env_str(source, "VOICE_AGENT_STT_MODEL", "bigmodel") or "bigmodel"
        return volcengine.STT(
            app_id=app_id,
            access_token=access_token,
            resource_id=resource_id,
            model_name=model_name,
            interim_results=True,
            end_window_size=300,
        )

    if normalized == "deepgram":
        api_key = _require_env(source, ("DEEPGRAM_API_KEY",), "Deepgram STT")
        model = _env_str(source, "VOICE_AGENT_STT_MODEL", "nova-3") or "nova-3"
        language = _env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh-CN") or "zh-CN"
        return deepgram.STT(
            api_key=api_key,
            model=model,
            language=language,
            interim_results=True,
            no_delay=True,
            endpointing_ms=25,
        )

    if normalized == "openai":
        api_key = _require_env(source, ("OPENAI_API_KEY",), "OpenAI STT")
        base_url = _env_str(source, "OPENAI_BASE_URL")
        model = (
            _env_str(source, "VOICE_AGENT_STT_MODEL", "gpt-4o-mini-transcribe")
            or "gpt-4o-mini-transcribe"
        )
        language = _env_str(source, "VOICE_AGENT_STT_LANGUAGE", "zh") or "zh"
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
    normalized = _normalize_provider(provider)
    temperature = _env_float(source, "VOICE_AGENT_LLM_TEMPERATURE", 0.6)

    if normalized == "dashscope":
        api_key = _require_env(source, ("DASHSCOPE_API_KEY",), "DashScope LLM")
        model = _env_str(source, "VOICE_AGENT_LLM_MODEL", "qwen-flash") or "qwen-flash"
        return aliyun.LLM(
            api_key=api_key,
            model=model,
            temperature=temperature,
        )

    if normalized == "volcengine":
        api_key = _require_env(source, ("VOLCENGINE_LLM_API_KEY",), "Volcengine LLM")
        base_url = (
            _env_str(
                source,
                "VOLCENGINE_LLM_BASE_URL",
                "https://ark.cn-beijing.volces.com/api/v3/",
            )
            or "https://ark.cn-beijing.volces.com/api/v3/"
        )
        model = (
            _env_str(source, "VOICE_AGENT_LLM_MODEL", "doubao-seed-2-0-lite-260215")
            or "doubao-seed-2-0-lite-260215"
        )
        return volcengine.LLM(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
        )

    if normalized == "openai":
        api_key = _require_env(source, ("OPENAI_API_KEY",), "OpenAI-compatible LLM")
        base_url = _env_str(source, "OPENAI_BASE_URL")
        model = _env_str(source, "VOICE_AGENT_LLM_MODEL", "gpt-4o-mini") or "gpt-4o-mini"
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
    normalized = _normalize_provider(provider)
    custom_voice = voice_override.strip() if voice_override and voice_override.strip() else None

    if normalized == "dashscope":
        api_key = _require_env(source, ("DASHSCOPE_API_KEY",), "DashScope TTS")
        model = _env_str(source, "VOICE_AGENT_TTS_MODEL", "cosyvoice-v3-flash") or "cosyvoice-v3-flash"
        voice = (
            custom_voice
            or _env_str(source, "VOICE_AGENT_TTS_VOICE", "longanyang")
            or "longanyang"
        )
        engine = CosyVoiceTTS if model.startswith("cosyvoice-") else aliyun.TTS
        return engine(
            api_key=api_key,
            model=model,
            voice=voice,
        )

    if normalized == "volcengine":
        app_id = _require_env(
            source, ("VOLCENGINE_TTS_APP_ID", "VOLCENGINE_APP_ID"), "Volcengine TTS"
        )
        access_token = _require_env(
            source,
            ("VOLCENGINE_TTS_ACCESS_TOKEN", "VOLCENGINE_ACCESS_TOKEN"),
            "Volcengine TTS",
        )
        resource_id = _env_str(source, "VOLCENGINE_TTS_RESOURCE_ID")
        voice = (
            custom_voice
            or _env_str(source, "VOICE_AGENT_TTS_VOICE", "zh_female_xiaohe_uranus_bigtts")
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
        api_key = _require_env(source, ("CARTESIA_API_KEY",), "Cartesia TTS")
        model = _env_str(source, "VOICE_AGENT_TTS_MODEL", "sonic-3") or "sonic-3"
        language = _env_str(source, "VOICE_AGENT_TTS_LANGUAGE", "zh") or "zh"
        voice = custom_voice or _env_str(source, "VOICE_AGENT_TTS_VOICE")
        kwargs: dict[str, object] = {
            "api_key": api_key,
            "model": model,
            "language": language,
        }
        if voice:
            kwargs["voice"] = voice
        return cartesia.TTS(**kwargs)  # type: ignore[arg-type]

    if normalized == "deepgram":
        api_key = _require_env(source, ("DEEPGRAM_API_KEY",), "Deepgram TTS")
        model = (
            custom_voice
            or _env_str(source, "VOICE_AGENT_TTS_MODEL", "aura-2-andromeda-en")
            or "aura-2-andromeda-en"
        )
        return deepgram.TTS(
            api_key=api_key,
            model=model,
        )

    if normalized == "openai":
        api_key = _require_env(source, ("OPENAI_API_KEY",), "OpenAI TTS")
        base_url = _env_str(source, "OPENAI_BASE_URL")
        model = (
            _env_str(source, "VOICE_AGENT_TTS_MODEL", "gpt-4o-mini-tts")
            or "gpt-4o-mini-tts"
        )
        voice = custom_voice or _env_str(source, "VOICE_AGENT_TTS_VOICE", "alloy") or "alloy"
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


def create_agent_session(
    *,
    vad_instance: vad.VAD | None = None,
    voice_override: str | None = None,
    env: Mapping[str, str] | None = None,
) -> agents.AgentSession:
    """创建支持插话打断的全双工 ``AgentSession``。"""
    cfg = resolve_pipeline_config(env)
    resolved_vad = vad_instance if vad_instance is not None else load_vad(env)
    stt_engine = build_stt(cfg.stt_provider, env)
    llm_engine = build_llm(cfg.llm_provider, env)
    tts_engine = build_tts(cfg.tts_provider, env, voice_override=voice_override)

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
        # SpeechAgent 根据合成方式选择流式或逐段 Markdown 过滤。
        tts_text_transforms=["filter_emoji"],
        # 让 VAD 插话检测从开场白的第一帧就开始生效。
        aec_warmup_duration=None,
    )
