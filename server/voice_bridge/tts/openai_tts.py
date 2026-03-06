"""OpenAI TTS — streaming synthesis using tts-1 / gpt-4o-mini-tts.

Supports:
- Streaming audio output for low TTFA (R-TTS-03)
- Tone/style instructions with gpt-4o-mini-tts (R-TTS-02)
- Multiple voice options
"""

from __future__ import annotations

import asyncio
import io
import logging
from typing import AsyncIterator

import numpy as np
import openai

from voice_bridge.config import settings
from voice_bridge.tts.base import StreamingTTS

logger = logging.getLogger(__name__)


class OpenAIStreamingTTS(StreamingTTS):
    """OpenAI TTS with streaming audio output."""

    def __init__(
        self,
        model: str | None = None,
        voice: str | None = None,
        chunk_size: int = 4096,
    ) -> None:
        self._model = model or settings.openai_tts_model
        self._voice = voice or settings.openai_tts_voice
        self._chunk_size = chunk_size
        self._client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
        self._cancelled = False

    async def synthesize(
        self,
        text: str,
        voice: str | None = None,
        instructions: str | None = None,
    ) -> AsyncIterator[bytes]:
        """Stream audio from OpenAI TTS API.

        Yields PCM16 24kHz mono audio chunks.
        """
        self._cancelled = False

        if not text.strip():
            return

        voice = voice or self._voice

        try:
            # Build TTS request
            kwargs: dict = {
                "model": self._model,
                "voice": voice,
                "input": text,
                "response_format": "pcm",  # Raw PCM16 24kHz mono
            }

            # gpt-4o-mini-tts supports tone instructions
            if instructions and "mini-tts" in self._model:
                kwargs["instructions"] = instructions

            async with self._client.audio.speech.with_streaming_response.create(
                **kwargs
            ) as response:
                async for chunk in response.iter_bytes(self._chunk_size):
                    if self._cancelled:
                        logger.debug("TTS cancelled mid-stream")
                        return
                    if chunk:
                        yield chunk

        except Exception:
            logger.exception("OpenAI TTS synthesis failed")
            return

    async def cancel(self) -> None:
        """Cancel in-progress synthesis."""
        self._cancelled = True
        logger.debug("TTS cancel requested")


class FillerAudioGenerator:
    """Pre-generates short filler audio for floor-holding cues (R-LAT-02).

    When TTFA > 700ms, the orchestrator plays one of these while waiting
    for the real response.
    """

    FILLERS = [
        "Mm-hmm.",
        "One moment.",
        "Let me think.",
        "Right.",
    ]

    def __init__(self) -> None:
        self._cache: dict[str, bytes] = {}
        self._tts = OpenAIStreamingTTS()

    async def pregenerate(self) -> None:
        """Pre-generate all filler audio into cache."""
        for filler in self.FILLERS:
            try:
                chunks = []
                async for chunk in self._tts.synthesize(
                    filler,
                    instructions="Speak naturally and briefly, as a conversational filler.",
                ):
                    chunks.append(chunk)
                self._cache[filler] = b"".join(chunks)
                logger.info("Pre-cached filler: '%s' (%d bytes)", filler, len(self._cache[filler]))
            except Exception:
                logger.warning("Failed to pre-cache filler: '%s'", filler)

    def get_filler(self, index: int = 0) -> bytes | None:
        """Get a pre-cached filler audio clip."""
        key = self.FILLERS[index % len(self.FILLERS)]
        return self._cache.get(key)

    @property
    def is_ready(self) -> bool:
        return len(self._cache) > 0
