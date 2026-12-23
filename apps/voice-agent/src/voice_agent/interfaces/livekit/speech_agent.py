"""将 Agent 的生命周期与流式节点交给注入的音频适配器。"""

from collections.abc import AsyncGenerator, AsyncIterable, Callable
from contextlib import aclosing

from livekit import agents, rtc
from livekit.agents.voice import io

Synthesize = Callable[[agents.AgentSession, AsyncIterable[str]], AsyncGenerator[rtc.AudioFrame, None]]


class SpeechAgent(agents.Agent):
    def __init__(
        self, *, instructions: str, synthesize: Synthesize,
        wrap_output: Callable[[io.AudioOutput], io.AudioOutput],
    ) -> None:
        super().__init__(instructions=instructions)
        self._synthesize = synthesize
        self._wrap_output = wrap_output

    async def on_enter(self) -> None:
        output = self.session.output.audio
        if output is not None:
            self.session.output.audio = self._wrap_output(output)

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: agents.ModelSettings
    ) -> AsyncGenerator[rtc.AudioFrame, None]:
        async with aclosing(self._synthesize(self.session, text)) as frames:
            async for frame in frames:
                yield frame
