"""Tests for the ASR hypothesis stabilizer (R-ASR-02)."""

import pytest

from voice_bridge.asr.stabilizer import HypothesisStabilizer


class TestHypothesisStabilizer:
    """Test word stability tracking and revoke detection."""

    def test_initial_state(self):
        stab = HypothesisStabilizer()
        assert stab.revokes_per_second == 0.0
        assert stab.is_stable

    def test_words_commit_after_repeated_updates(self):
        stab = HypothesisStabilizer(min_stable_updates=3)

        # First update: nothing committed yet
        result1 = stab.update(["hello", "world"])
        assert len(result1.committed_words) == 0
        assert result1.unstable_tail == ["hello", "world"]

        # Second update: same words, still not enough
        result2 = stab.update(["hello", "world"])
        assert len(result2.committed_words) == 0

        # Third update: words should now be committed
        result3 = stab.update(["hello", "world"])
        assert result3.committed_words == ["hello", "world"]
        assert result3.unstable_tail == []

    def test_high_stability_commits_immediately(self):
        stab = HypothesisStabilizer(stability_threshold=0.8)

        # High stability should commit on first update
        result = stab.update(["hello", "world"], stability=0.9)
        assert result.committed_words == ["hello", "world"]

    def test_revoke_detection(self):
        stab = HypothesisStabilizer(stability_threshold=0.9)

        # Commit some words
        stab.update(["the", "cat"], stability=0.95)
        assert stab._committed == ["the", "cat"]

        # Now the ASR changes its mind
        result = stab.update(["the", "hat"], stability=0.95)
        assert result.revoke_count == 1

    def test_new_words_added_incrementally(self):
        stab = HypothesisStabilizer(stability_threshold=0.9)

        stab.update(["hello"], stability=0.95)
        assert stab._committed == ["hello"]

        result = stab.update(["hello", "world"], stability=0.95)
        assert result.committed_words == ["hello", "world"]

    def test_reset_clears_state(self):
        stab = HypothesisStabilizer(stability_threshold=0.9)
        stab.update(["hello"], stability=0.95)
        stab.reset()
        assert stab._committed == []
        assert stab._total_updates == 0

    def test_revokes_per_second_limit(self):
        stab = HypothesisStabilizer(max_revokes_per_sec=0.5)
        assert stab.is_stable

        # Force high revoke count
        stab._revoke_count = 100
        import time
        stab._start_time = time.monotonic() - 1.0  # 1 second ago
        assert not stab.is_stable  # 100 revokes/sec > 0.5
