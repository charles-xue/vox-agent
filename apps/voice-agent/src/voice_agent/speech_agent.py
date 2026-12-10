"""按标点分段向 LiveKit 语音合成流提交文本。"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import aclosing
import re

from livekit import agents, rtc
from livekit.agents import tts
from livekit.agents.voice.transcription.filters import filter_markdown


_PUNCTUATION = "，。！？；、,.!?;"
# 查看数字后逗号或句点的下一个字符，以保留 1,000 或 3.14 等数字。
_BOUNDARY = re.compile(r"[，。！？；、!?;]|(?<!\d)[,.]|[,.](?=\D)")


async def _speech_segments(text: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    pending = ""
    async for chunk in text:
        scan_from = max(0, len(pending) - 1)
        pending += chunk
        start = 0
        for boundary in _BOUNDARY.finditer(pending, scan_from):
            segment = pending[start : boundary.end()]
            start = boundary.end()
            if segment.strip().rstrip(_PUNCTUATION).strip():
                yield segment
        pending = pending[start:]

    if pending.strip().rstrip(_PUNCTUATION).strip():
        yield pending


async def _segment_chunks(segment: str) -> AsyncGenerator[str, None]:
    yield segment


class SpeechAgent(agents.Agent):
    """将完整分段交给会话配置的 TTS 供应商。"""

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: agents.ModelSettings
    ) -> AsyncGenerator[rtc.AudioFrame, None]:
        engine = self.session.tts
        if engine is None:
            raise RuntimeError("SpeechAgent requires a TTS engine")

        adapter = None
        if not engine.capabilities.streaming:
            adapter = tts.StreamAdapter(tts=engine)
            engine = adapter

        try:
            conn_options = self.session.conn_options.tts_conn_options
            async with aclosing(_speech_segments(text)) as segments:
                async for segment in segments:
                    spoken_text = "".join(
                        [chunk async for chunk in filter_markdown(_segment_chunks(segment))]
                    )
                    if not spoken_text.strip().rstrip(_PUNCTUATION).strip():
                        continue
                    # LiveKit 的每个 SynthesizeStream 实例只接受一个文本段。
                    async with engine.stream(conn_options=conn_options) as stream:
                        stream.push_text(spoken_text)
                        stream.end_input()
                        async for audio in stream:
                            yield audio.frame
        finally:
            if adapter is not None:
                await adapter.aclose()
