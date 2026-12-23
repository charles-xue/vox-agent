"""应用拥有合成流的生命周期，音频帧按原对象透传。"""

from collections.abc import AsyncGenerator
from typing import Protocol, TypeVar

from voice_agent.domain.speech.numbers import SpeechPart

Frame = TypeVar("Frame", covariant=True)


class DuplexStream(Protocol[Frame]):
    def push_parts(self, parts: list[SpeechPart]) -> None: ...
    def end_input(self) -> None: ...
    def frames(self, sample_rate: int | None) -> AsyncGenerator[Frame, None]: ...
    async def aclose(self) -> None: ...


class SegmentSynthesizer(Protocol[Frame]):
    def synthesize_segment(self, text: str) -> AsyncGenerator[Frame, None]: ...
