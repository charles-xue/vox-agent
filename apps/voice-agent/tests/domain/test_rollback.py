"""回滚只依赖已捕获的音频时间和可信原文边界。"""

import pytest

from voice_agent.domain.conversation.rollback import confirmed_history
from voice_agent.domain.speech.playback import SynthesisSegment
from voice_agent.domain.speech.timeline import SentenceTimeline, Word


@pytest.mark.parametrize("position", [-1, float("nan"), float("inf")])
def test_invalid_playback_position_does_not_commit_text(position):
    segment = SynthesisSegment("您好", audio_duration=.1, complete=True)
    assert confirmed_history([(0, segment)], position, .1) == (0, "")


def test_history_clamps_to_captured_audio_after_timing_revision():
    first = SynthesisSegment("您好，", audio_duration=.3, complete=True)
    second = SentenceTimeline()
    second.append_spoken("请确认")
    second.revise(0, "请确认", [Word(0, 1, "请", 0, 100), Word(1, 3, "确认", 100, 200)], None)
    segments = [(0, first), (.3, second)]
    assert confirmed_history(segments, .9, .5) == (.5, "您好，请确认")
    second.revise(0, "", [Word(1, 3, "确认", 100, 300)], None)
    assert confirmed_history(segments, .9, .5) == (.5, "您好，请")
