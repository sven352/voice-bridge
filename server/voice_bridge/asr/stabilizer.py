"""ASR Hypothesis Stabilizer — prevents UI/dialogue thrash from partial changes.

Implements the stability-aware commit strategy from the design spec (R-ASR-02):
- Maintain a buffer of "unstable tail" tokens
- Only commit words once they survive N updates or exceed a stability threshold
- Track revokes/sec as an SLO metric
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class StabilityState:
    """Current stabilizer state."""

    committed_words: list[str] = field(default_factory=list)
    unstable_tail: list[str] = field(default_factory=list)
    committed_text: str = ""
    full_text: str = ""
    revoke_count: int = 0
    total_updates: int = 0


class HypothesisStabilizer:
    """Tracks streaming ASR partial results and stabilizes output.

    Words are only "committed" (shown as stable in UI, usable for intent
    detection) once they've survived multiple updates without changing.
    """

    def __init__(
        self,
        stability_threshold: float = 0.85,
        min_stable_updates: int = 3,
        max_revokes_per_sec: float = 0.5,
    ) -> None:
        self._stability_threshold = stability_threshold
        self._min_stable_updates = min_stable_updates
        self._max_revokes_per_sec = max_revokes_per_sec

        # State
        self._committed: list[str] = []
        self._word_update_counts: dict[int, int] = {}  # word_index → update count
        self._last_partial_words: list[str] = []
        self._revoke_count = 0
        self._start_time = time.monotonic()
        self._total_updates = 0

    def update(self, words: list[str], stability: float = 0.5) -> StabilityState:
        """Process a new partial ASR result.

        Args:
            words: The current full list of recognized words.
            stability: ASR-reported stability score (0-1).

        Returns:
            StabilityState with committed and unstable portions.
        """
        self._total_updates += 1

        # Detect revokes: committed words that changed
        revoked = False
        for i, committed_word in enumerate(self._committed):
            if i >= len(words) or words[i].lower() != committed_word.lower():
                # A committed word was revoked!
                self._revoke_count += 1
                revoked = True
                logger.warning(
                    "ASR revoke at word %d: '%s' → '%s'",
                    i,
                    committed_word,
                    words[i] if i < len(words) else "<deleted>",
                )
                # Roll back to the point of divergence
                self._committed = self._committed[:i]
                break

        # Update word stability counts
        for i in range(len(self._committed), len(words)):
            if i < len(self._last_partial_words) and (
                words[i].lower() == self._last_partial_words[i].lower()
            ):
                self._word_update_counts[i] = self._word_update_counts.get(i, 0) + 1
            else:
                self._word_update_counts[i] = 1

        # Promote stable words to committed
        new_committed_end = len(self._committed)
        for i in range(len(self._committed), len(words)):
            count = self._word_update_counts.get(i, 0)
            if count >= self._min_stable_updates or stability >= self._stability_threshold:
                new_committed_end = i + 1
            else:
                break  # Stop at first unstable word

        self._committed = words[:new_committed_end]
        unstable_tail = words[new_committed_end:]
        self._last_partial_words = words.copy()

        committed_text = " ".join(self._committed)
        full_text = " ".join(words)

        return StabilityState(
            committed_words=self._committed.copy(),
            unstable_tail=unstable_tail,
            committed_text=committed_text,
            full_text=full_text,
            revoke_count=self._revoke_count,
            total_updates=self._total_updates,
        )

    @property
    def revokes_per_second(self) -> float:
        """Current revoke rate — SLO target is ≤ 0.5/sec."""
        elapsed = time.monotonic() - self._start_time
        if elapsed < 0.1:
            return 0.0
        return self._revoke_count / elapsed

    @property
    def is_stable(self) -> bool:
        """True if revoke rate is within SLO bounds."""
        return self.revokes_per_second <= self._max_revokes_per_sec

    def reset(self) -> None:
        """Reset for a new utterance."""
        self._committed = []
        self._word_update_counts = {}
        self._last_partial_words = []
        self._revoke_count = 0
        self._start_time = time.monotonic()
        self._total_updates = 0
