"""记录语音代理各管道阶段的结构化时延指标。"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import time

from livekit import agents
from livekit.agents import llm, metrics

from voice_agent.domain.conversation.call_script import CallScript

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _SpeechTurnMetrics:
    """按 ``speech_id`` 累计句尾检测（EOU）、LLM 和 TTS 的时延。"""

    eou_delay_ms: float | None = None
    transcription_delay_ms: float | None = None
    llm_ttft_ms: float | None = None
    tts_ttfb_ms: float | None = None
    logged_e2e: bool = False


@dataclass(slots=True)
class SessionTelemetryTracker:
    """记录轮次时间戳，并输出 VAD、ASR、LLM 和 TTS 的结构化指标。"""

    room_name: str
    _speech_started_at: float | None = None
    _speech_ended_at: float | None = None
    _awaiting_agent_reply: bool = False
    _turns: dict[str, _SpeechTurnMetrics] = field(default_factory=dict)

    def _turn(self, speech_id: str) -> _SpeechTurnMetrics:
        if len(self._turns) > 64:
            oldest_key = next(iter(self._turns))
            self._turns.pop(oldest_key, None)
        if speech_id not in self._turns:
            self._turns[speech_id] = _SpeechTurnMetrics()
        return self._turns[speech_id]

    def on_user_state_changed(self, ev: agents.UserStateChangedEvent) -> None:
        now = time.monotonic()
        if ev.new_state == "speaking":
            self._speech_started_at = now
            self._awaiting_agent_reply = False
            logger.info("[VAD] 用户语音开始 | room=%s", self.room_name)
        elif ev.old_state == "speaking" and ev.new_state != "speaking":
            duration_ms = (
                (now - self._speech_started_at) * 1000.0
                if self._speech_started_at is not None
                else 0.0
            )
            self._speech_ended_at = now
            self._awaiting_agent_reply = True
            logger.info(
                "[VAD] 用户语音结束 | room=%s speech_duration_ms=%.1f",
                self.room_name,
                duration_ms,
            )

    def on_user_input_transcribed(self, ev: agents.UserInputTranscribedEvent) -> None:
        text = ev.transcript.strip()
        if not text:
            return
        if ev.is_final:
            now = time.monotonic()
            since_vad_end_ms = (
                (now - self._speech_ended_at) * 1000.0
                if self._speech_ended_at is not None
                else 0.0
            )
            logger.info(
                "[ASR] 识别最终文本 | room=%s elapsed_since_vad_end_ms=%.1f text=%r",
                self.room_name,
                since_vad_end_ms,
                text,
            )
        else:
            logger.debug(
                "[ASR] 识别中间文本 | room=%s text=%r",
                self.room_name,
                text,
            )

    def on_agent_state_changed(self, ev: agents.AgentStateChangedEvent) -> None:
        now = time.monotonic()
        if ev.new_state == "speaking":
            if self._awaiting_agent_reply and self._speech_ended_at is not None:
                wall_e2e_ms = (now - self._speech_ended_at) * 1000.0
                self._awaiting_agent_reply = False
                logger.info(
                    "[E2E] 语音端到端首音响应耗时 (wall-clock) | room=%s response_ms=%.1f",
                    self.room_name,
                    wall_e2e_ms,
                )
            else:
                logger.info("[Agent] 开始语音播报 | room=%s", self.room_name)
        elif ev.old_state == "speaking" and ev.new_state == "listening":
            logger.info("[Agent] 语音播报完成，进入监听 | room=%s", self.room_name)

    def on_speech_created(self, ev: agents.SpeechCreatedEvent) -> None:
        handle = ev.speech_handle

        def _on_speech_done(done_handle: agents.voice.SpeechHandle) -> None:
            if done_handle.interrupted:
                logger.info(
                    "[Barge-in] 用户插话打断 Agent 当前播报 | room=%s speech_id=%s source=%s",
                    self.room_name,
                    done_handle.id,
                    ev.source,
                )

        handle.add_done_callback(_on_speech_done)

    def on_conversation_item_added(self, ev: agents.ConversationItemAddedEvent) -> None:
        item = ev.item
        if isinstance(item, llm.ChatMessage) and item.role == "assistant":
            text = (item.text_content or "").strip()
            if text:
                logger.info(
                    "[LLM] 生成回复文本 | room=%s interrupted=%s text=%r",
                    self.room_name,
                    getattr(item, "interrupted", False),
                    text,
                )

    def on_metrics_collected(self, ev: agents.MetricsCollectedEvent) -> None:
        m = ev.metrics
        if isinstance(m, metrics.EOUMetrics):
            eou_ms = m.end_of_utterance_delay * 1000.0
            asr_ms = m.transcription_delay * 1000.0
            turn_cb_ms = m.on_user_turn_completed_delay * 1000.0
            logger.info(
                "[EOU/ASR] 句尾端点与转写耗时 | room=%s speech_id=%s "
                "eou_delay_ms=%.1f asr_transcription_delay_ms=%.1f turn_cb_ms=%.1f",
                self.room_name,
                m.speech_id,
                eou_ms,
                asr_ms,
                turn_cb_ms,
            )
            if m.speech_id:
                turn = self._turn(m.speech_id)
                turn.eou_delay_ms = eou_ms
                turn.transcription_delay_ms = asr_ms
                self._maybe_log_pipeline_e2e(m.speech_id, turn)

        elif isinstance(m, metrics.STTMetrics):
            logger.info(
                "[ASR] 流式识别统计 | room=%s duration_ms=%.1f audio_duration_ms=%.1f streamed=%s",
                self.room_name,
                m.duration * 1000.0,
                m.audio_duration * 1000.0,
                m.streamed,
            )

        elif isinstance(m, metrics.LLMMetrics):
            ttft_ms = m.ttft * 1000.0
            duration_ms = m.duration * 1000.0
            logger.info(
                "[LLM] 首字耗时 (TTFT) | room=%s speech_id=%s ttft_ms=%.1f "
                "total_ms=%.1f tokens=%d tok_per_s=%.1f cancelled=%s",
                self.room_name,
                m.speech_id,
                ttft_ms,
                duration_ms,
                m.completion_tokens,
                m.tokens_per_second,
                m.cancelled,
            )
            if m.speech_id and not m.cancelled and m.ttft >= 0:
                turn = self._turn(m.speech_id)
                if turn.llm_ttft_ms is None:
                    turn.llm_ttft_ms = ttft_ms
                self._maybe_log_pipeline_e2e(m.speech_id, turn)

        elif isinstance(m, metrics.TTSMetrics):
            ttfb_ms = m.ttfb * 1000.0
            duration_ms = m.duration * 1000.0
            audio_ms = m.audio_duration * 1000.0
            logger.info(
                "[TTS] 首帧耗时 (TTFB) | room=%s speech_id=%s ttfb_ms=%.1f "
                "synthesis_ms=%.1f audio_ms=%.1f chars=%d cancelled=%s",
                self.room_name,
                m.speech_id,
                ttfb_ms,
                duration_ms,
                audio_ms,
                m.characters_count,
                m.cancelled,
            )
            if m.speech_id and not m.cancelled and m.ttfb >= 0:
                turn = self._turn(m.speech_id)
                if turn.tts_ttfb_ms is None:
                    turn.tts_ttfb_ms = ttfb_ms
                self._maybe_log_pipeline_e2e(m.speech_id, turn)

        elif isinstance(m, metrics.VADMetrics):
            logger.debug(
                "[VAD] 推理统计 | room=%s idle_s=%.2f inference_count=%d inference_total_ms=%.1f",
                self.room_name,
                m.idle_time,
                m.inference_count,
                m.inference_duration_total * 1000.0,
            )

    def _maybe_log_pipeline_e2e(self, speech_id: str, turn: _SpeechTurnMetrics) -> None:
        if turn.logged_e2e:
            return
        if (
            turn.eou_delay_ms is not None
            and turn.llm_ttft_ms is not None
            and turn.tts_ttfb_ms is not None
        ):
            turn.logged_e2e = True
            total_ms = turn.eou_delay_ms + turn.llm_ttft_ms + turn.tts_ttfb_ms
            logger.info(
                "[E2E] 端到端总响应耗时 (pipeline) | room=%s speech_id=%s total_ms=%.1f "
                "(eou_ms=%.1f + llm_ttft_ms=%.1f + tts_ttfb_ms=%.1f, asr_delay_ms=%.1f)",
                self.room_name,
                speech_id,
                total_ms,
                turn.eou_delay_ms,
                turn.llm_ttft_ms,
                turn.tts_ttfb_ms,
                turn.transcription_delay_ms or 0.0,
            )

    def on_error(self, ev: agents.ErrorEvent) -> None:
        logger.error(
            "[Error] 语音管道组件异常 | room=%s source=%s error=%s",
            self.room_name,
            type(ev.source).__name__,
            ev.error,
        )


def log_room_joined(room_name: str, job_id: str, connect_ms: float) -> None:
    """记录加入房间的事件。"""
    logger.info(
        "[Room] 房间加入成功 | room=%s job_id=%s connect_ms=%.1f",
        room_name,
        job_id,
        connect_ms,
    )


def log_metadata_parsed(room_name: str, script: CallScript) -> None:
    """记录从房间元数据解析出的话术配置。"""
    logger.info(
        "[Metadata] Metadata 解析结果 | room=%s used_fallback=%s voice=%r greeting=%r system_prompt=%r",
        room_name,
        script.used_fallback,
        script.voice or "default",
        script.greeting,
        script.system_prompt,
    )


def attach_session_telemetry(
    session: agents.AgentSession,
    *,
    room_name: str,
) -> SessionTelemetryTracker:
    """订阅 ``AgentSession`` 事件并输出各阶段的结构化时延。"""
    tracker = SessionTelemetryTracker(room_name=room_name)
    session.on("user_state_changed", tracker.on_user_state_changed)
    session.on("user_input_transcribed", tracker.on_user_input_transcribed)
    session.on("agent_state_changed", tracker.on_agent_state_changed)
    session.on("speech_created", tracker.on_speech_created)
    session.on("conversation_item_added", tracker.on_conversation_item_added)
    session.on("metrics_collected", tracker.on_metrics_collected)
    session.on("error", tracker.on_error)
    return tracker
