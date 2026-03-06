"""Turn-taking policy — rules + model-assisted prediction.

Baseline implementation uses rule-based floor management (R-DM-01):
- Bot speaks when: EoU detected + user not speaking
- Bot yields when: user speech onset while bot speaking
- Bot backchannels when: user speaking for > 2.5s at clause boundary

Model-assisted prediction (VAP) is a future enhancement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class FloorAction(str, Enum):
    """What the bot should do at a decision point."""

    SPEAK = "speak"          # Bot takes the floor
    WAIT = "wait"            # Bot waits (user may continue)
    YIELD = "yield"          # Bot yields to user (barge-in)
    BACKCHANNEL = "backchannel"  # Bot emits a short acknowledging cue


@dataclass
class TurnSignals:
    """Signals available for turn-taking decisions."""

    user_is_speaking: bool = False
    bot_is_speaking: bool = False
    silence_duration_ms: int = 0
    user_speech_duration_ms: int = 0
    eou_detected: bool = False
    asr_has_content: bool = False
    asr_confidence: float = 1.0
    pending_continuation: bool = False  # User resumed recently


class TurnPolicy:
    """Rule-based turn-taking policy.

    Implements the baseline rules from the design spec.
    Can be extended with model-assisted prediction.
    """

    def __init__(
        self,
        silence_threshold_ms: int = 600,
        backchannel_threshold_ms: int = 2500,
        continuation_window_ms: int = 600,
    ) -> None:
        self._silence_threshold_ms = silence_threshold_ms
        self._backchannel_threshold_ms = backchannel_threshold_ms
        self._continuation_window_ms = continuation_window_ms

    def decide(self, signals: TurnSignals) -> FloorAction:
        """Decide the next floor action based on current signals.

        Priority order:
        1. If user is speaking while bot is speaking → YIELD (barge-in)
        2. If user recently resumed (continuation) → WAIT
        3. If EoU detected and user not speaking → SPEAK
        4. If user has been speaking a long time → BACKCHANNEL (optional)
        5. Default → WAIT
        """
        # Rule 1: User barge-in
        if signals.user_is_speaking and signals.bot_is_speaking:
            return FloorAction.YIELD

        # Rule 2: User continuation (resumed within window)
        if signals.pending_continuation:
            return FloorAction.WAIT

        # Rule 3: User finished speaking
        if signals.eou_detected and not signals.user_is_speaking:
            if signals.asr_has_content:
                return FloorAction.SPEAK
            else:
                return FloorAction.WAIT  # Silence without content

        # Rule 4: Backchannel opportunity
        if (
            signals.user_is_speaking
            and signals.user_speech_duration_ms >= self._backchannel_threshold_ms
            and not signals.bot_is_speaking
        ):
            return FloorAction.BACKCHANNEL

        return FloorAction.WAIT
