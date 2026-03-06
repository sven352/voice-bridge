"""OpenAI ASR — streaming transcription using gpt-4o-transcribe.

For the cascade backend, we accumulate audio during a user turn and send it
to OpenAI's transcription endpoint. Partial results are generated locally
by chunking the audio into overlapping segments for responsiveness.
"""

from __future__ import annotations

import asyncio
import io
import logging
from typing import AsyncIterator

import numpy as np
import openai

from voice_bridge.asr.base import ASRResult, StreamingASR
from voice_bridge.config import settings
from voice_bridge.models import _now_ms

logger = logging.getLogger(__name__)


class OpenAIStreamingASR(StreamingASR):
    """OpenAI transcription with pseudo-streaming via chunked recognition.

    Strategy:
    - Accumulate audio in a buffer
    - Every N ms, send accumulated audio to OpenAI for a partial transcript
    - On finish(), send full audio for final transcript

    This gives us incremental results while using OpenAI's batch transcription API.
    For true streaming, the Realtime backend is preferred.
    """

    def __init__(
        self,
        model: str | None = None,
        partial_interval_ms: int = 500,
    ) -> None:
        self._model = model or settings.openai_asr_model
        self._client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
        self._partial_interval_ms = partial_interval_ms

        self._audio_buffer = bytearray()
        self._result_queue: asyncio.Queue[ASRResult] = asyncio.Queue()
        self._is_active = False
        self._partial_task: asyncio.Task[None] | None = None
        self._last_partial_text = ""
        self._start_time_ms = 0

    async def start(self) -> None:
        self._audio_buffer = bytearray()
        self._is_active = True
        self._last_partial_text = ""
        self._start_time_ms = _now_ms()
        self._partial_task = asyncio.create_task(self._partial_loop())
        logger.debug("OpenAI ASR started")

    async def feed_audio(self, audio: bytes) -> None:
        if self._is_active:
            self._audio_buffer.extend(audio)

    async def finish(self) -> ASRResult:
        self._is_active = False
        if self._partial_task:
            self._partial_task.cancel()
            try:
                await self._partial_task
            except asyncio.CancelledError:
                pass

        # Final transcription of full audio
        if len(self._audio_buffer) < 1600:  # Less than ~33ms of audio
            result = ASRResult(text="", is_final=True)
        else:
            text = await self._transcribe(bytes(self._audio_buffer))
            result = ASRResult(
                text=text,
                is_final=True,
                words=text.split(),
                timestamp_ms=_now_ms(),
            )

        await self._result_queue.put(result)
        return result

    async def results(self) -> AsyncIterator[ASRResult]:
        while self._is_active or not self._result_queue.empty():
            try:
                result = await asyncio.wait_for(self._result_queue.get(), timeout=0.1)
                yield result
                if result.is_final:
                    return
            except asyncio.TimeoutError:
                continue

    async def cancel(self) -> None:
        self._is_active = False
        if self._partial_task:
            self._partial_task.cancel()
        logger.debug("OpenAI ASR cancelled")

    async def _partial_loop(self) -> None:
        """Periodically transcribe accumulated audio for partial results."""
        try:
            while self._is_active:
                await asyncio.sleep(self._partial_interval_ms / 1000.0)
                if not self._is_active:
                    break
                if len(self._audio_buffer) < 4800:  # At least ~100ms
                    continue

                text = await self._transcribe(bytes(self._audio_buffer))
                if text and text != self._last_partial_text:
                    self._last_partial_text = text
                    await self._result_queue.put(
                        ASRResult(
                            text=text,
                            is_final=False,
                            words=text.split(),
                            timestamp_ms=_now_ms(),
                        )
                    )
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Partial transcription loop error")

    async def _transcribe(self, audio_bytes: bytes) -> str:
        """Send audio to OpenAI transcription API."""
        try:
            # Convert PCM16 to WAV in memory
            audio_np = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            wav_buffer = io.BytesIO()

            import soundfile as sf

            sf.write(wav_buffer, audio_np, settings.sample_rate, format="WAV", subtype="PCM_16")
            wav_buffer.seek(0)
            wav_buffer.name = "audio.wav"

            response = await self._client.audio.transcriptions.create(
                model=self._model,
                file=wav_buffer,
                response_format="text",
            )
            return response.strip() if isinstance(response, str) else str(response).strip()
        except Exception:
            logger.exception("OpenAI transcription failed")
            return self._last_partial_text  # Return last known good
