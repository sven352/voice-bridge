"""Shared test fixtures."""

import asyncio
from typing import Any

import pytest

from voice_bridge.models import VoiceEvent


@pytest.fixture
def event_collector():
    """Fixture that provides an event callback and list to collect events."""
    events: list[VoiceEvent] = []

    async def collector(event: VoiceEvent) -> None:
        events.append(event)

    return collector, events


@pytest.fixture
def sample_audio_silence():
    """1 second of silence as PCM16 24kHz."""
    import numpy as np

    samples = np.zeros(24000, dtype=np.int16)
    return samples.tobytes()


@pytest.fixture
def sample_audio_tone():
    """1 second of 440Hz tone as PCM16 24kHz."""
    import numpy as np

    t = np.linspace(0, 1.0, 24000, endpoint=False)
    tone = (np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16)
    return tone.tobytes()
