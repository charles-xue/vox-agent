"""环境加载、供应商预设与轮次参数。"""

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Mapping

from dotenv import load_dotenv

DEFAULT_LIVEKIT_WS_URL = "ws://127.0.0.1:7880"


def load_environment(repo_root: Path | None = None) -> None:
    """读取根目录的 ``.env`` 和可选的模块 ``.env``，保留已有环境变量。

    将 ``call-control`` 使用的 ``LIVEKIT_WS_URL`` 映射为 ``livekit-agents`` 所需的
    ``LIVEKIT_URL``，本地开发默认使用 ``ws://127.0.0.1:7880``。
    """
    module_dir = Path(__file__).resolve().parents[3]
    resolved_root = repo_root if repo_root is not None else module_dir.parents[1]

    for candidate in (module_dir / ".env", resolved_root / ".env"):
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=False)

    if not os.environ.get("LIVEKIT_URL"):
        ws_url = os.environ.get("LIVEKIT_WS_URL", "").strip() or DEFAULT_LIVEKIT_WS_URL
        os.environ["LIVEKIT_URL"] = ws_url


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


def env_str(env: Mapping[str, str], key: str, default: str | None = None) -> str | None:
    val = env.get(key)
    if val is None:
        return default
    stripped = val.strip()
    return stripped if stripped else default


def require_env(env: Mapping[str, str], keys: tuple[str, ...], component: str) -> str:
    for key in keys:
        val = env_str(env, key)
        if val:
            return val
    joined = " / ".join(keys)
    raise ValueError(f"Missing required environment variable ({joined}) for {component}")


def env_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env_str(env, key)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {key}={raw!r} must be a float") from exc


def _env_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env_str(env, key)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {key}={raw!r} must be an integer") from exc


def normalize_provider(name: str) -> str:
    normalized = name.strip().lower()
    if normalized == "aliyun":
        return "dashscope"
    return normalized


def resolve_pipeline_config(env: Mapping[str, str] | None = None) -> PipelineConfig:
    """从环境变量解析供应商选择和轮次检测参数。"""
    source = env if env is not None else os.environ
    preset_raw = (env_str(source, "VOICE_AGENT_PROVIDER", "dashscope") or "dashscope").lower()
    if preset_raw not in _PRESET_MAP:
        supported = ", ".join(sorted(_PRESET_MAP))
        raise ValueError(
            f"Unsupported VOICE_AGENT_PROVIDER={preset_raw!r}. Supported presets: {supported}"
        )
    default_stt, default_llm, default_tts = _PRESET_MAP[preset_raw]

    stt_provider = normalize_provider(
        env_str(source, "VOICE_AGENT_STT_PROVIDER", default_stt) or default_stt
    )
    llm_provider = normalize_provider(
        env_str(source, "VOICE_AGENT_LLM_PROVIDER", default_llm) or default_llm
    )
    tts_provider = normalize_provider(
        env_str(source, "VOICE_AGENT_TTS_PROVIDER", default_tts) or default_tts
    )

    return PipelineConfig(
        stt_provider=stt_provider,
        llm_provider=llm_provider,
        tts_provider=tts_provider,
        vad_min_speech_duration=env_float(source, "VOICE_AGENT_VAD_MIN_SPEECH_DURATION", 0.05),
        vad_min_silence_duration=env_float(source, "VOICE_AGENT_VAD_MIN_SILENCE_DURATION", 0.25),
        vad_activation_threshold=env_float(source, "VOICE_AGENT_VAD_ACTIVATION_THRESHOLD", 0.5),
        min_endpointing_delay=env_float(source, "VOICE_AGENT_MIN_ENDPOINTING_DELAY", 0.2),
        max_endpointing_delay=env_float(source, "VOICE_AGENT_MAX_ENDPOINTING_DELAY", 0.8),
        min_interruption_duration=env_float(
            source, "VOICE_AGENT_MIN_INTERRUPTION_DURATION", _DEFAULT_MIN_INTERRUPTION_DURATION
        ),
        min_interruption_words=_env_int(source, "VOICE_AGENT_MIN_INTERRUPTION_WORDS", 0),
    )
