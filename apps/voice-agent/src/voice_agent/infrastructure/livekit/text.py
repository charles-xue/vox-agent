"""清理模型回复中的 Markdown，普通双向输入不等待分隔符。"""

from collections.abc import AsyncGenerator, AsyncIterable
import re

from livekit.agents.voice.transcription.filters import filter_markdown


async def _segment_chunks(segment: str) -> AsyncGenerator[str, None]:
    yield segment


async def clean_segment(segment: str) -> str:
    return "".join([chunk async for chunk in filter_markdown(_segment_chunks(segment))])


async def duplex_chunks(text: AsyncIterable[str]) -> AsyncGenerator[str, None]:
    # SDK 的 Markdown 过滤器会等待分隔符。纯文本直接发，遇到标记后再交给跨块过滤器。
    chunks = aiter(text)
    line_start = True
    async for chunk in chunks:
        if (re.search(r"[*_`~\[#>]|\n\s*[-+]|!\[", chunk)
                or (line_start and re.match(r"\s*[-+]", chunk))):
            async def marked_text() -> AsyncGenerator[str, None]:
                yield chunk
                async for rest in chunks:
                    yield rest

            async for filtered in filter_markdown(marked_text()):
                yield filtered
            return
        if "\n" in chunk:
            line_start = not chunk.rsplit("\n", 1)[1].strip()
        elif chunk.strip():
            line_start = False
        yield chunk
