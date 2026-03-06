"""Abstract streaming TTS interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import AsyncIterator


class StreamingTTS(ABC):
    """Abstract interface for streaming text-to-speech.

    Implementations must support:
    - Generating audio from text chunks incrementally
    - Streaming audio chunks as they become available
    - Cancellation mid-generation
    """

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        voice: str | None = None,
        instructions: str | None = None,
    ) -> AsyncIterator[bytes]:
        """Generate audio from text, yielding PCM16 chunks as they're ready.

        Args:
            text: The text to speak.
            voice: Optional voice override.
            instructions: Optional tone/style instructions (for models that support it).

        Yields:
            PCM16 audio chunks at 24kHz mono.
        """
        ...

    @abstractmethod
    async def cancel(self) -> None:
        """Cancel any in-progress synthesis."""
        ...
