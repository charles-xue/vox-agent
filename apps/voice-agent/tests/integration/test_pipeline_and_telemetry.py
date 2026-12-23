"""测试多供应商语音管道的组装、遥测日志和 Worker 配置。"""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from livekit import agents
from livekit.agents import llm, metrics
from livekit.plugins import aliyun, cartesia, deepgram, openai, volcengine
import pytest

from voice_agent.bootstrap.providers import build_llm, build_stt, build_tts, load_vad
from voice_agent.bootstrap.settings import (
    DEFAULT_LIVEKIT_WS_URL,
    load_environment,
    resolve_pipeline_config,
)
from voice_agent.bootstrap.worker import entrypoint
from voice_agent.infrastructure.observability.telemetry import SessionTelemetryTracker


def test_resolve_pipeline_config_presets_and_overrides() -> None:
    default_cfg = resolve_pipeline_config({})
    assert (default_cfg.stt_provider, default_cfg.llm_provider, default_cfg.tts_provider) == (
        "dashscope",
        "dashscope",
        "dashscope",
    )

    volc_cfg = resolve_pipeline_config({"VOICE_AGENT_PROVIDER": "volcengine"})
    assert (volc_cfg.stt_provider, volc_cfg.llm_provider, volc_cfg.tts_provider) == (
        "volcengine",
        "volcengine",
        "volcengine",
    )

    global_cfg = resolve_pipeline_config(
        {
            "VOICE_AGENT_PROVIDER": "global",
            "VOICE_AGENT_LLM_PROVIDER": "aliyun",
        }
    )
    assert (global_cfg.stt_provider, global_cfg.llm_provider, global_cfg.tts_provider) == (
        "deepgram",
        "dashscope",
        "cartesia",
    )


def test_build_dashscope_providers() -> None:
    env = {"DASHSCOPE_API_KEY": "sk-test-dashscope", "VOICE_AGENT_TTS_VOICE": "longanyang"}
    assert isinstance(build_stt("dashscope", env), aliyun.STT)
    assert isinstance(build_llm("dashscope", env), aliyun.LLM)
    tts_default = build_tts("dashscope", env)
    assert isinstance(tts_default, aliyun.TTS)
    assert tts_default._opts.voice == "longanyang"

    tts_override = build_tts("dashscope", env, voice_override="longyingmu_v3")
    assert isinstance(tts_override, aliyun.TTS)
    assert tts_override._opts.voice == "longyingmu_v3"


def test_build_volcengine_providers() -> None:
    env = {
        "VOLCENGINE_APP_ID": "test-app-id",
        "VOLCENGINE_ACCESS_TOKEN": "test-access-token",
        "VOLCENGINE_LLM_API_KEY": "test-ark-key",
    }
    assert isinstance(build_stt("volcengine", env), volcengine.STT)
    assert isinstance(build_llm("volcengine", env), volcengine.LLM)
    assert isinstance(build_tts("volcengine", env), volcengine.TTS)


def test_build_deepgram_openai_cartesia_providers() -> None:
    env = {
        "DEEPGRAM_API_KEY": "dg-test-key",
        "OPENAI_API_KEY": "sk-test-openai",
        "OPENAI_BASE_URL": "https://api.deepseek.com/v1",
        "VOICE_AGENT_LLM_MODEL": "deepseek-chat",
        "CARTESIA_API_KEY": "cartesia-test-key",
    }
    assert isinstance(build_stt("deepgram", env), deepgram.STT)
    assert isinstance(build_llm("openai", env), openai.LLM)
    assert isinstance(build_tts("cartesia", env), cartesia.TTS)


def test_missing_credentials_raise_clear_error() -> None:
    with pytest.raises(ValueError, match="DASHSCOPE_API_KEY"):
        build_stt("dashscope", {})

    with pytest.raises(ValueError, match="VOLCENGINE_TTS_APP_ID"):
        build_tts("volcengine", {})


def test_load_local_silero_vad() -> None:
    vad_model = load_vad({"VOICE_AGENT_VAD_MIN_SILENCE_DURATION": "0.22"})
    assert vad_model is not None


def test_telemetry_logs_vad_asr_llm_tts_and_e2e(caplog: pytest.LogCaptureFixture) -> None:
    tracker = SessionTelemetryTracker(room_name="call-1001")

    with caplog.at_level(logging.INFO):
        tracker.on_user_state_changed(
            agents.UserStateChangedEvent(old_state="listening", new_state="speaking")
        )
        tracker.on_user_state_changed(
            agents.UserStateChangedEvent(old_state="speaking", new_state="listening")
        )
        tracker.on_user_input_transcribed(
            agents.UserInputTranscribedEvent(
                transcript="请问明天能送货吗？",
                is_final=True,
                language="zh",
            )
        )

        tracker.on_metrics_collected(
            agents.MetricsCollectedEvent(
                metrics=metrics.EOUMetrics(
                    timestamp=1.0,
                    end_of_utterance_delay=0.22,
                    transcription_delay=0.11,
                    on_user_turn_completed_delay=0.01,
                    speech_id="speech-1",
                )
            )
        )
        tracker.on_metrics_collected(
            agents.MetricsCollectedEvent(
                metrics=metrics.LLMMetrics(
                    label="llm",
                    request_id="req-1",
                    timestamp=1.3,
                    duration=0.45,
                    ttft=0.28,
                    cancelled=False,
                    completion_tokens=18,
                    prompt_tokens=64,
                    prompt_cached_tokens=0,
                    total_tokens=82,
                    tokens_per_second=40.0,
                    speech_id="speech-1",
                )
            )
        )
        tracker.on_metrics_collected(
            agents.MetricsCollectedEvent(
                metrics=metrics.TTSMetrics(
                    label="tts",
                    request_id="req-2",
                    timestamp=1.5,
                    ttfb=0.16,
                    duration=0.50,
                    audio_duration=1.8,
                    cancelled=False,
                    characters_count=16,
                    streamed=True,
                    speech_id="speech-1",
                )
            )
        )
        tracker.on_conversation_item_added(
            agents.ConversationItemAddedEvent(
                item=llm.ChatMessage(role="assistant", content=["可以的，明天上午为您安排派送。"])
            )
        )
        tracker.on_agent_state_changed(
            agents.AgentStateChangedEvent(old_state="thinking", new_state="speaking")
        )

        # 在播报句柄上模拟插话打断。
        callbacks: list[object] = []
        fake_handle = MagicMock()
        fake_handle.id = "speech-barge"
        fake_handle.interrupted = True
        fake_handle.add_done_callback.side_effect = callbacks.append
        tracker.on_speech_created(
            agents.SpeechCreatedEvent.model_construct(
                user_initiated=False,
                source="say",
                speech_handle=fake_handle,
            )
        )
        assert len(callbacks) == 1
        callbacks[0](fake_handle)  # type: ignore[operator]

    joined_logs = "\n".join(rec.message for rec in caplog.records)
    assert "[VAD] 用户语音开始" in joined_logs
    assert "[VAD] 用户语音结束" in joined_logs
    assert "[ASR] 识别最终文本" in joined_logs
    assert "[LLM] 首字耗时 (TTFT)" in joined_logs
    assert "[TTS] 首帧耗时 (TTFB)" in joined_logs
    assert "[E2E] 端到端总响应耗时 (pipeline)" in joined_logs
    assert "total_ms=660.0" in joined_logs
    assert "[Barge-in] 用户插话打断 Agent 当前播报" in joined_logs


def test_load_environment_bridges_livekit_ws_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LIVEKIT_URL", raising=False)
    monkeypatch.delenv("LIVEKIT_WS_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("LIVEKIT_WS_URL=ws://127.0.0.1:7880\n", encoding="utf-8")

    load_environment(repo_root=tmp_path)
    import os

    assert os.environ["LIVEKIT_URL"] == DEFAULT_LIVEKIT_WS_URL


@pytest.mark.asyncio
async def test_entrypoint_parses_metadata_starts_session_and_greets() -> None:
    fake_session = MagicMock()
    fake_session.start = AsyncMock()
    fake_session.say = MagicMock()
    fake_session.on = MagicMock()

    fake_ctx = MagicMock()
    fake_ctx.is_fake_job.return_value = False
    fake_ctx.connect = AsyncMock()
    fake_ctx.wait_for_participant = AsyncMock(
        return_value=SimpleNamespace(identity="caller-12345")
    )
    fake_ctx.room = SimpleNamespace(
        name="call-12345",
        metadata='{"systemPrompt":"测试外呼提示词","greeting":"您好，请问是王先生吗？","voice":"longyingmu_v3"}',
    )
    fake_ctx.job = SimpleNamespace(
        id="job-99",
        room=SimpleNamespace(name="call-12345", metadata=""),
    )
    fake_ctx.proc = SimpleNamespace(userdata={})

    with patch(
        "voice_agent.bootstrap.worker.create_agent_session", return_value=fake_session
    ) as mock_create_session:
        await entrypoint(fake_ctx)

    mock_create_session.assert_called_once_with(
        vad_instance=None,
        voice_override="longyingmu_v3",
    )

    fake_ctx.connect.assert_awaited_once_with(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
    fake_session.start.assert_awaited_once()
    started_agent = fake_session.start.call_args.kwargs["agent"]
    assert started_agent.instructions == "测试外呼提示词"
    fake_ctx.wait_for_participant.assert_awaited_once()
    fake_session.say.assert_called_once_with("您好，请问是王先生吗？", allow_interruptions=True)
