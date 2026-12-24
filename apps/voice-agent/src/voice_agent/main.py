"""VoxAgent 实时语音代理的 Worker 命令行入口。"""

import logging
import os

from livekit.agents import cli

from voice_agent.bootstrap.settings import load_environment
from voice_agent.bootstrap.worker import build_worker_options


def run() -> None:
    """命令行入口（`uv run voice-agent dev` 或 `python -m voice_agent.main dev`）。"""
    logging.basicConfig(
        level=os.environ.get("VOICE_AGENT_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)-5s [%(name)s] %(message)s",
    )
    load_environment()
    cli.run_app(build_worker_options())


if __name__ == "__main__":
    run()
