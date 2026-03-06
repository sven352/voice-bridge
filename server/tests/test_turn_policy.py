"""Tests for turn-taking policy."""

import pytest

from voice_bridge.dialogue.turn_policy import FloorAction, TurnPolicy, TurnSignals


class TestTurnPolicy:
    """Test rule-based floor management decisions."""

    def setup_method(self):
        self.policy = TurnPolicy()

    def test_yield_on_barge_in(self):
        """User speaking while bot speaking → YIELD."""
        signals = TurnSignals(user_is_speaking=True, bot_is_speaking=True)
        assert self.policy.decide(signals) == FloorAction.YIELD

    def test_speak_on_eou(self):
        """End-of-utterance detected with content → SPEAK."""
        signals = TurnSignals(
            eou_detected=True,
            user_is_speaking=False,
            asr_has_content=True,
        )
        assert self.policy.decide(signals) == FloorAction.SPEAK

    def test_wait_on_eou_no_content(self):
        """End-of-utterance but no ASR content → WAIT (don't speak into nothing)."""
        signals = TurnSignals(
            eou_detected=True,
            user_is_speaking=False,
            asr_has_content=False,
        )
        assert self.policy.decide(signals) == FloorAction.WAIT

    def test_wait_on_continuation(self):
        """User resumed recently → WAIT (avoid cut-off, R-TURN-02)."""
        signals = TurnSignals(
            eou_detected=True,
            pending_continuation=True,
            asr_has_content=True,
        )
        assert self.policy.decide(signals) == FloorAction.WAIT

    def test_backchannel_on_long_user_turn(self):
        """User talking for > 2.5s → BACKCHANNEL."""
        signals = TurnSignals(
            user_is_speaking=True,
            user_speech_duration_ms=3000,
            bot_is_speaking=False,
        )
        assert self.policy.decide(signals) == FloorAction.BACKCHANNEL

    def test_wait_by_default(self):
        """No special signals → WAIT."""
        signals = TurnSignals()
        assert self.policy.decide(signals) == FloorAction.WAIT
