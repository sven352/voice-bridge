"""Abstract streaming ASR interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncIterator


@dataclass
class ASRResult:
    """A single ASR recognition result (partial or final)."""

    text: str
    is_final: bool = False
    confidence: float = 1.0
    stability: float = 1.0
    words: list[str] = field(default_factory=list)
    timestamp_ms: int = 0


class StreamingASR(ABC):
    """Abstract interface for streaming speech-to-text.

    Implementations must support:
    - Feeding audio chunks incrementally
    - Yielding partial results as they become available
    - Producing a final result when the utterance ends
    """

    @abstractmethod
    async def start(self) -> None:
        """Initialize the ASR session/stream."""
        ...

    @abstractmethod
    async def feed_audio(self, audio: bytes) -> None:
        """Feed a chunk of PCM16 audio to the recognizer."""
        ...

    @abstractmethod
    async def finish(self) -> ASRResult:
        """Signal end of audio and get the final transcript."""
        ...

    @abstractmethod
    def results(self) -> AsyncIterator[ASRResult]:
        """Async iterator yielding partial and final results as they arrive."""
        ...

    @abstractmethod
    async def cancel(self) -> None:
        """Cancel the current recognition stream."""
        ...
