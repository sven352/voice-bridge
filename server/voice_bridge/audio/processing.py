"""Audio preprocessing — noise suppression, gain control, echo cancellation stubs.

For the MVP, the browser's WebRTC APM handles AEC/NS/AGC on the client side.
This module provides server-side helpers for cases where client-side processing
is insufficient or unavailable (e.g., raw WebSocket transport).
"""

from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger(__name__)


def normalize_gain(audio: np.ndarray, target_rms: float = 0.1) -> np.ndarray:
    """Simple RMS-based gain normalization.

    Brings audio to a consistent level for VAD/ASR reliability.
    """
    rms = float(np.sqrt(np.mean(audio**2)))
    if rms < 1e-6:
        return audio
    gain = target_rms / rms
    # Soft clip to avoid distortion
    gain = min(gain, 10.0)
    return np.clip(audio * gain, -1.0, 1.0)


def pcm16_to_float32(audio_bytes: bytes) -> np.ndarray:
    """Convert PCM16 bytes to float32 [-1, 1] numpy array."""
    return np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0


def float32_to_pcm16(audio: np.ndarray) -> bytes:
    """Convert float32 numpy array to PCM16 bytes."""
    clipped = np.clip(audio * 32768.0, -32768, 32767)
    return clipped.astype(np.int16).tobytes()


class EchoCancellationStub:
    """Placeholder for server-side AEC.

    In production, this would use WebRTC APM's native AEC or a similar library.
    For the MVP, echo cancellation is handled client-side via browser WebRTC
    constraints (echoCancellation: true).
    """

    def __init__(self) -> None:
        self._reference_buffer: list[np.ndarray] = []
        logger.info("Echo cancellation stub initialized (client-side AEC expected)")

    def set_reference(self, bot_audio: np.ndarray) -> None:
        """Feed bot output audio as the AEC reference signal."""
        self._reference_buffer.append(bot_audio)
        # Keep only last ~1 second of reference
        max_frames = 50  # ~1s at 20ms frames
        if len(self._reference_buffer) > max_frames:
            self._reference_buffer = self._reference_buffer[-max_frames:]

    def process(self, mic_audio: np.ndarray) -> np.ndarray:
        """Process mic audio with echo cancellation. Stub: returns input unchanged."""
        # TODO: Integrate proper AEC (e.g., speexdsp or webrtc-audio-processing bindings)
        return mic_audio
