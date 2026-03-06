"""Voice Activity Detection wrapper using Silero VAD.

Provides a streaming interface: feed audio frames, get speech/silence events.
Designed for real-time use at 20 ms frame intervals.
"""

from __future__ import annotations

import logging
from enum import Enum

import numpy as np

from voice_bridge.config import settings
from voice_bridge.models import _now_ms

logger = logging.getLogger(__name__)


class VADState(str, Enum):
    SILENCE = "silence"
    SPEECH = "speech"


class SileroVAD:
    """Streaming wrapper around Silero VAD (ONNX).

    Usage:
        vad = SileroVAD()
        for frame in audio_frames:
            events = vad.process_frame(frame)
            # events is a list of (VADState, timestamp_ms) transitions
    """

    def __init__(
        self,
        threshold: float | None = None,
        sample_rate: int | None = None,
    ) -> None:
        self.threshold = threshold or settings.vad_threshold
        self.sample_rate = sample_rate or settings.sample_rate
        self._state = VADState.SILENCE
        self._speech_start_ms: int | None = None

        # Silence tracking for endpointing
        self._silence_start_ms: int | None = None
        self._consecutive_speech_frames = 0
        self._consecutive_silence_frames = 0

        # Minimum frames to confirm a transition (debounce)
        self._min_speech_frames = 3   # ~60ms at 20ms frames
        self._min_silence_frames = 2  # ~40ms at 20ms frames

        # Load Silero model
        self._model = self._load_model()

    def _load_model(self) -> object:
        """Load the Silero VAD ONNX model."""
        try:
            import torch

            model, utils = torch.hub.load(
                repo_or_dir="snakers4/silero-vad",
                model="silero_vad",
                onnx=True,
                trust_repo=True,
            )
            logger.info("Silero VAD loaded (ONNX)")
            return model
        except Exception:
            logger.warning("Silero VAD unavailable, using energy-based fallback")
            return None

    def process_frame(self, frame: bytes | np.ndarray) -> list[tuple[VADState, int]]:
        """Process one audio frame and return any state transitions.

        Args:
            frame: PCM16 audio bytes or float32 numpy array.

        Returns:
            List of (new_state, timestamp_ms) tuples. Usually 0 or 1 items.
        """
        now = _now_ms()
        probability = self._get_speech_probability(frame)
        is_speech = probability >= self.threshold

        transitions: list[tuple[VADState, int]] = []

        if is_speech:
            self._consecutive_speech_frames += 1
            self._consecutive_silence_frames = 0
            self._silence_start_ms = None

            if (
                self._state == VADState.SILENCE
                and self._consecutive_speech_frames >= self._min_speech_frames
            ):
                self._state = VADState.SPEECH
                self._speech_start_ms = now
                transitions.append((VADState.SPEECH, now))
        else:
            self._consecutive_silence_frames += 1
            self._consecutive_speech_frames = 0

            if self._silence_start_ms is None and self._state == VADState.SPEECH:
                self._silence_start_ms = now

            if (
                self._state == VADState.SPEECH
                and self._consecutive_silence_frames >= self._min_silence_frames
            ):
                self._state = VADState.SILENCE
                transitions.append((VADState.SILENCE, now))

        return transitions

    @property
    def silence_duration_ms(self) -> int:
        """How long has the user been silent (0 if currently speaking)."""
        if self._state == VADState.SPEECH or self._silence_start_ms is None:
            return 0
        return _now_ms() - self._silence_start_ms

    @property
    def is_speaking(self) -> bool:
        return self._state == VADState.SPEECH

    def reset(self) -> None:
        """Reset state for a new turn."""
        self._state = VADState.SILENCE
        self._speech_start_ms = None
        self._silence_start_ms = None
        self._consecutive_speech_frames = 0
        self._consecutive_silence_frames = 0
        if self._model and hasattr(self._model, "reset_states"):
            self._model.reset_states()

    def _get_speech_probability(self, frame: bytes | np.ndarray) -> float:
        """Get speech probability for a frame."""
        if isinstance(frame, bytes):
            audio = np.frombuffer(frame, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            audio = frame

        if self._model is not None:
            try:
                import torch

                tensor = torch.from_numpy(audio)
                prob = self._model(tensor, self.sample_rate).item()
                return float(prob)
            except Exception:
                logger.debug("Silero inference failed, falling back to energy")

        # Energy-based fallback
        energy = float(np.sqrt(np.mean(audio**2)))
        return min(energy * 10.0, 1.0)
