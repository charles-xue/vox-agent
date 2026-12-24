"""复用 LiveKit 阿里云插件的鉴权、连接池与 PCM 配置。"""

from livekit.agents import APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS
from livekit.plugins import aliyun

from voice_agent.infrastructure.tts.cosyvoice.stream import CosyVoiceStream


class CosyVoiceTTS(aliyun.TTS):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.capabilities.aligned_transcript = True

    @property
    def model(self) -> str:
        return self._opts.model

    @property
    def provider(self) -> str:
        return "dashscope"

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> CosyVoiceStream:
        return CosyVoiceStream(self, conn_options)

    async def aclose(self) -> None:
        await self._pool.aclose()
