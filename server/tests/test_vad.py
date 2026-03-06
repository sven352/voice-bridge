"""Tests for the VAD wrapper."""

import numpy as np
import pytest

from voice_bridge.audio.vad import SileroVAD, VADState


class TestSileroVAD:
    """Test VAD state transitions and timing."""

    def test_initial_state_is_silence(self):
        vad = SileroVAD()
        assert not vad.is_speaking
        assert vad.silence_duration_ms == 0

    def test_silence_input_stays_silent(self, sample_audio_silence):
        vad = SileroVAD()
        frame_size = 480  # 20ms at 24kHz

        for i in range(0, len(sample_audio_silence), frame_size * 2):
            frame = sample_audio_silence[i : i + frame_size * 2]
            if len(frame) == frame_size * 2:
                transitions = vad.process_frame(frame)
                # Should not transition to speech on silence
                for state, _ in transitions:
                    assert state != VADState.SPEECH

    def test_loud_tone_triggers_speech(self, sample_audio_tone):
        vad = SileroVAD(threshold=0.01)  # Very low threshold for energy-based fallback
        frame_size = 480

        saw_speech = False
        for i in range(0, len(sample_audio_tone), frame_size * 2):
            frame = sample_audio_tone[i : i + frame_size * 2]
            if len(frame) == frame_size * 2:
                transitions = vad.process_frame(frame)
                for state, _ in transitions:
                    if state == VADState.SPEECH:
                        saw_speech = True

        assert saw_speech, "VAD should detect speech in a loud tone"

    def test_reset_clears_state(self):
        vad = SileroVAD()
        vad._state = VADState.SPEECH
        vad._consecutive_speech_frames = 10

        vad.reset()
        assert not vad.is_speaking
        assert vad._consecutive_speech_frames == 0

    def test_silence_duration_tracking(self):
        vad = SileroVAD()
        # Simulate speech then silence
        vad._state = VADState.SPEECH
        assert vad.silence_duration_ms == 0  # Speaking, no silence
