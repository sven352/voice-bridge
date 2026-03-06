"""Modular cascade backend (control-first path).

Pipeline: Audio → VAD → Endpointing → ASR → LLM → TTS → Audio Out

This backend gives maximum control over each stage, allows vendor swapping,
and enables deep instrumentation. Each stage is cancellable via turn_id.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import openai

from voice_bridge.asr.openai_asr import OpenAIStreamingASR
from voice_bridge.asr.stabilizer import HypothesisStabilizer
from voice_bridge.audio.vad import SileroVAD, VADState
from voice_bridge.backends.base import EventCallback, SessionHandle, VoiceBackend
from voice_bridge.config import settings
from voice_bridge.models import (
    BargeInAckEvent,
    BotAudioChunkEvent,
    ErrorEvent,
    TimingRecord,
    TranscriptFinalEvent,
    TranscriptPartialEvent,
    TurnState,
    TurnStateEvent,
    _now_ms,
)
from voice_bridge.tts.openai_tts import FillerAudioGenerator, OpenAIStreamingTTS

logger = logging.getLogger(__name__)


class _CascadeSession:
    """Internal state for one cascade pipeline session."""

    def __init__(
        self,
        handle: SessionHandle,
        on_event: EventCallback,
    ) -> None:
        self.handle = handle
        self.on_event = on_event

        # Pipeline components
        self.vad = SileroVAD()
        self.asr = OpenAIStreamingASR()
        self.stabilizer = HypothesisStabilizer()
        self.tts = OpenAIStreamingTTS()
        self.filler = FillerAudioGenerator()

        # LLM client
        self._llm_client = openai.AsyncOpenAI(api_key=settings.openai_api_key)

        # State
        self._state = TurnState.IDLE
        self._is_processing = False
        self._pipeline_task: asyncio.Task[None] | None = None
        self._timing = TimingRecord(session_id=handle.session_id)
        self._conversation_history: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "You are a helpful voice assistant. Be concise and conversational. "
                    "Respond naturally as if having a real-time spoken conversation. "
                    "Keep responses brief — typically 1-3 sentences unless the user "
                    "asks for more detail."
                ),
            }
        ]

    async def initialize(self) -> None:
        """Pre-warm components."""
        # Pre-generate filler audio for floor-holding (R-LAT-02)
        asyncio.create_task(self.filler.pregenerate())

    async def process_audio(self, audio: bytes) -> None:
        """Process an incoming audio chunk through the pipeline."""
        sid = self.handle.session_id

        # --- Stage 1: VAD ---
        transitions = self.vad.process_frame(audio)

        for state, ts in transitions:
            if state == VADState.SPEECH:
                if self._state == TurnState.BOT_SPEAKING:
                    # Barge-in! User started speaking over bot
                    await self._handle_barge_in()

                if self._state != TurnState.USER_SPEAKING:
                    # New user turn
                    self.handle.reset_cancel()
                    turn_id = self.handle.next_turn()
                    self._timing = TimingRecord(session_id=sid, turn_id=turn_id)
                    self._state = TurnState.USER_SPEAKING

                    await self.on_event(
                        TurnStateEvent(
                            session_id=sid,
                            state=TurnState.USER_SPEAKING,
                            turn_id=turn_id,
                        )
                    )

                    # Start ASR for this turn
                    self.stabilizer.reset()
                    await self.asr.start()

            elif state == VADState.SILENCE:
                if self._state == TurnState.USER_SPEAKING:
                    # Check if silence is long enough to be end-of-turn
                    pass  # Handled by endpointing check below

        # --- Stage 2: Feed audio to ASR during speech ---
        if self._state == TurnState.USER_SPEAKING:
            await self.asr.feed_audio(audio)

            # Process any partial results
            try:
                # Non-blocking check for results
                while not self.asr._result_queue.empty():
                    result = self.asr._result_queue.get_nowait()
                    if result.words:
                        stable = self.stabilizer.update(result.words, result.stability)
                        await self.on_event(
                            TranscriptPartialEvent(
                                session_id=sid,
                                turn_id=self.handle.turn_id,
                                text=stable.full_text,
                                is_final=False,
                                stability=result.stability,
                                committed_index=len(stable.committed_words),
                            )
                        )
            except Exception:
                pass

        # --- Stage 3: Endpointing (silence-duration-based) ---
        if (
            self._state == TurnState.USER_SPEAKING
            and not self.vad.is_speaking
            and self.vad.silence_duration_ms >= settings.silence_duration_ms
        ):
            await self._handle_end_of_turn()

    async def _handle_end_of_turn(self) -> None:
        """User has finished speaking — run LLM → TTS pipeline."""
        sid = self.handle.session_id
        turn_id = self.handle.turn_id

        # Finalize ASR
        self._state = TurnState.THINKING
        await self.on_event(
            TurnStateEvent(session_id=sid, state=TurnState.THINKING, turn_id=turn_id)
        )

        eou_time = _now_ms()
        self._timing.eou_delay_ms = self.vad.silence_duration_ms

        final_result = await self.asr.finish()
        user_text = final_result.text.strip()

        if not user_text:
            self._state = TurnState.IDLE
            await self.on_event(
                TurnStateEvent(session_id=sid, state=TurnState.IDLE, turn_id=turn_id)
            )
            return

        await self.on_event(
            TranscriptFinalEvent(session_id=sid, turn_id=turn_id, text=user_text)
        )

        # Add to conversation history (R-CTX-01)
        self._conversation_history.append({"role": "user", "content": user_text})

        # Trim history to last ~10 turns
        max_messages = 21  # system + 10 user + 10 assistant
        if len(self._conversation_history) > max_messages:
            self._conversation_history = (
                self._conversation_history[:1]  # keep system
                + self._conversation_history[-(max_messages - 1) :]
            )

        # --- Stage 4: LLM response (streaming) ---
        self._pipeline_task = asyncio.create_task(
            self._generate_and_speak(user_text, turn_id, eou_time)
        )

    async def _generate_and_speak(
        self, user_text: str, turn_id: int, eou_time: int
    ) -> None:
        """Stream LLM response through TTS and back to the user."""
        sid = self.handle.session_id

        try:
            # Floor-holding: if response takes > 700ms, play filler (R-LAT-02)
            filler_task = asyncio.create_task(self._maybe_play_filler(eou_time, turn_id))

            # Stream LLM response
            llm_start = _now_ms()
            full_response = ""
            sentence_buffer = ""

            stream = await self._llm_client.chat.completions.create(
                model=settings.openai_chat_model,
                messages=self._conversation_history,
                stream=True,
                max_tokens=500,
            )

            first_token_received = False
            first_audio_sent = False

            async for chunk in stream:
                if self.handle.is_cancelled:
                    logger.debug("LLM generation cancelled (turn %d)", turn_id)
                    filler_task.cancel()
                    return

                delta = chunk.choices[0].delta.content if chunk.choices[0].delta.content else ""
                if not delta:
                    continue

                if not first_token_received:
                    first_token_received = True
                    self._timing.llm_first_token_ms = _now_ms() - llm_start
                    filler_task.cancel()  # Cancel filler since real response is coming

                full_response += delta
                sentence_buffer += delta

                # Send complete sentences to TTS for streaming
                sentences = self._split_sentences(sentence_buffer)
                if len(sentences) > 1:
                    # All but last are complete sentences
                    for sentence in sentences[:-1]:
                        if self.handle.is_cancelled:
                            return
                        await self._speak_sentence(
                            sentence, turn_id, not first_audio_sent, eou_time
                        )
                        first_audio_sent = True
                    sentence_buffer = sentences[-1]

            # Speak any remaining text
            if sentence_buffer.strip() and not self.handle.is_cancelled:
                await self._speak_sentence(
                    sentence_buffer, turn_id, not first_audio_sent, eou_time
                )
                first_audio_sent = True

            # Add assistant response to history
            if full_response:
                self._conversation_history.append(
                    {"role": "assistant", "content": full_response}
                )

            # Turn complete
            if not self.handle.is_cancelled:
                self._state = TurnState.IDLE
                await self.on_event(
                    TurnStateEvent(session_id=sid, state=TurnState.IDLE, turn_id=turn_id)
                )

                self._timing.ttfa_ms = (
                    self._timing.tts_first_chunk_ms
                    if self._timing.tts_first_chunk_ms
                    else _now_ms() - eou_time
                )

        except asyncio.CancelledError:
            logger.debug("Pipeline cancelled for turn %d", turn_id)
        except Exception:
            logger.exception("Pipeline error for turn %d", turn_id)
            await self.on_event(
                ErrorEvent(
                    session_id=sid,
                    code="pipeline_error",
                    message="Error generating response",
                    recoverable=True,
                )
            )

    async def _speak_sentence(
        self, text: str, turn_id: int, is_first: bool, eou_time: int
    ) -> None:
        """Send a sentence through TTS and stream audio chunks to the client."""
        sid = self.handle.session_id

        if is_first:
            self._state = TurnState.BOT_SPEAKING
            await self.on_event(
                TurnStateEvent(session_id=sid, state=TurnState.BOT_SPEAKING, turn_id=turn_id)
            )

        first_chunk = True
        async for audio_chunk in self.tts.synthesize(
            text,
            instructions="Speak naturally and conversationally.",
        ):
            if self.handle.is_cancelled:
                await self.tts.cancel()
                return

            if first_chunk:
                first_chunk = False
                if is_first:
                    self._timing.tts_first_chunk_ms = _now_ms() - eou_time

            await self.on_event(
                BotAudioChunkEvent(
                    session_id=sid,
                    turn_id=turn_id,
                    audio=audio_chunk,
                )
            )

    async def _maybe_play_filler(self, eou_time: int, turn_id: int) -> None:
        """Play a filler cue if response takes > 700ms (R-LAT-02)."""
        try:
            await asyncio.sleep(0.7)  # Wait 700ms

            if self.handle.is_cancelled or self._state == TurnState.BOT_SPEAKING:
                return

            filler_audio = self.filler.get_filler()
            if filler_audio:
                logger.debug("Playing filler for turn %d (response delayed)", turn_id)
                await self.on_event(
                    BotAudioChunkEvent(
                        session_id=self.handle.session_id,
                        turn_id=turn_id,
                        audio=filler_audio,
                    )
                )
        except asyncio.CancelledError:
            pass

    async def _handle_barge_in(self) -> None:
        """User interrupted the bot — stop everything."""
        stopped_turn = self.handle.turn_id
        self.handle.request_cancel()

        # Cancel TTS
        await self.tts.cancel()

        # Cancel pipeline task
        if self._pipeline_task and not self._pipeline_task.done():
            self._pipeline_task.cancel()

        await self.on_event(
            BargeInAckEvent(
                session_id=self.handle.session_id,
                stopped_turn_id=stopped_turn,
            )
        )

        logger.info("Barge-in handled: stopped turn %d", stopped_turn)

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        """Split text into sentences for incremental TTS.

        Splits on sentence-ending punctuation while preserving the punctuation.
        """
        parts = re.split(r"(?<=[.!?])\s+", text)
        return [p for p in parts if p.strip()]

    async def close(self) -> None:
        """Cleanup."""
        self.handle.request_cancel()
        if self._pipeline_task and not self._pipeline_task.done():
            self._pipeline_task.cancel()
        await self.asr.cancel()
        await self.tts.cancel()
        self.vad.reset()


class CascadeBackend(VoiceBackend):
    """Modular cascade backend — control-first path.

    Wires VAD → ASR → LLM → TTS with full cancellation support
    and instrumentation at every stage.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, _CascadeSession] = {}

    async def start_session(
        self,
        session_id: str,
        config: dict[str, Any],
        on_event: EventCallback,
    ) -> SessionHandle:
        handle = SessionHandle(session_id)
        session = _CascadeSession(handle, on_event)
        self._sessions[session_id] = session
        await session.initialize()
        logger.info("Cascade session %s started", session_id)
        return handle

    async def send_audio(self, session_id: str, audio: bytes) -> None:
        session = self._sessions.get(session_id)
        if session:
            await session.process_audio(audio)

    async def interrupt(self, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session:
            await session._handle_barge_in()

    async def end_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
            logger.info("Cascade session %s ended", session_id)
