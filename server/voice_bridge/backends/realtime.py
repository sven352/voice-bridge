"""OpenAI Realtime API backend (natural-first path).

Uses the OpenAI Realtime API over WebSocket for speech-to-speech interaction.
OpenAI handles VAD, endpointing, ASR, reasoning, and TTS internally —
we just forward audio and translate events to our unified protocol.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

import httpx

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

logger = logging.getLogger(__name__)

REALTIME_WS_URL = "wss://api.openai.com/v1/realtime"


class _RealtimeSession:
    """Internal state for one Realtime API session."""

    def __init__(
        self,
        handle: SessionHandle,
        on_event: EventCallback,
    ) -> None:
        self.handle = handle
        self.on_event = on_event
        self.ws: Any = None
        self._recv_task: asyncio.Task[None] | None = None
        self._timing = TimingRecord(session_id=handle.session_id)
        self._bot_speaking = False

    async def connect(self) -> None:
        """Open WebSocket to OpenAI Realtime API."""
        import websockets

        headers = {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "OpenAI-Beta": "realtime=v1",
        }
        url = f"{REALTIME_WS_URL}?model={settings.openai_realtime_model}"
        self.ws = await websockets.connect(url, additional_headers=headers)

        # Configure session
        await self._send(
            {
                "type": "session.update",
                "session": {
                    "modalities": ["audio", "text"],
                    "voice": settings.openai_realtime_voice,
                    "input_audio_format": "pcm16",
                    "output_audio_format": "pcm16",
                    "input_audio_transcription": {"model": settings.openai_asr_model},
                    "turn_detection": {
                        "type": "server_vad",
                        "threshold": settings.vad_threshold,
                        "silence_duration_ms": settings.silence_duration_ms,
                    },
                    "instructions": (
                        "You are a helpful voice assistant. Be concise and conversational. "
                        "Respond naturally as if having a real-time spoken conversation."
                    ),
                },
            }
        )
        self._recv_task = asyncio.create_task(self._receive_loop())
        logger.info("Realtime session %s connected", self.handle.session_id)

    async def _send(self, data: dict[str, Any]) -> None:
        if self.ws:
            await self.ws.send(json.dumps(data))

    async def send_audio(self, audio: bytes) -> None:
        """Forward PCM16 audio to the Realtime API."""
        encoded = base64.b64encode(audio).decode("ascii")
        await self._send(
            {"type": "input_audio_buffer.append", "audio": encoded}
        )

    async def interrupt(self) -> None:
        """Cancel current response on barge-in."""
        stopped_turn = self.handle.turn_id
        await self._send({"type": "response.cancel"})
        await self._send({"type": "input_audio_buffer.clear"})
        self.handle.request_cancel()
        self._bot_speaking = False

        await self.on_event(
            BargeInAckEvent(
                session_id=self.handle.session_id,
                stopped_turn_id=stopped_turn,
            )
        )
        await self.on_event(
            TurnStateEvent(
                session_id=self.handle.session_id,
                state=TurnState.IDLE,
                turn_id=self.handle.turn_id,
            )
        )

    async def close(self) -> None:
        if self._recv_task:
            self._recv_task.cancel()
        if self.ws:
            await self.ws.close()
        logger.info("Realtime session %s closed", self.handle.session_id)

    # ------------------------------------------------------------------
    # Event receive loop — translate OpenAI events to our protocol
    # ------------------------------------------------------------------
    async def _receive_loop(self) -> None:
        """Continuously read events from the Realtime WebSocket."""
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                await self._handle_server_event(msg)
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Realtime receive loop error for %s", self.handle.session_id)
            await self.on_event(
                ErrorEvent(
                    session_id=self.handle.session_id,
                    code="realtime_disconnect",
                    message="Lost connection to OpenAI Realtime API",
                    recoverable=True,
                )
            )

    async def _handle_server_event(self, msg: dict[str, Any]) -> None:
        """Map OpenAI Realtime events to VoiceEvent instances."""
        etype = msg.get("type", "")
        sid = self.handle.session_id

        # --- User speech detection ---
        if etype == "input_audio_buffer.speech_started":
            if self._bot_speaking:
                # User is barging in
                await self.interrupt()
            self.handle.reset_cancel()
            turn_id = self.handle.next_turn()
            self._timing = TimingRecord(session_id=sid, turn_id=turn_id)
            await self.on_event(
                TurnStateEvent(session_id=sid, state=TurnState.USER_SPEAKING, turn_id=turn_id)
            )

        elif etype == "input_audio_buffer.speech_stopped":
            await self.on_event(
                TurnStateEvent(
                    session_id=sid, state=TurnState.THINKING, turn_id=self.handle.turn_id
                )
            )

        # --- Transcription ---
        elif etype == "conversation.item.input_audio_transcription.completed":
            transcript = msg.get("transcript", "")
            await self.on_event(
                TranscriptFinalEvent(
                    session_id=sid,
                    turn_id=self.handle.turn_id,
                    text=transcript,
                )
            )

        # --- Bot audio ---
        elif etype == "response.audio.delta":
            if self.handle.is_cancelled:
                return
            audio_b64 = msg.get("delta", "")
            audio_bytes = base64.b64decode(audio_b64)

            if not self._bot_speaking:
                self._bot_speaking = True
                self._timing.ttfa_ms = _now_ms() - (self._timing.tts_first_chunk_ms or _now_ms())
                await self.on_event(
                    TurnStateEvent(
                        session_id=sid,
                        state=TurnState.BOT_SPEAKING,
                        turn_id=self.handle.turn_id,
                    )
                )

            await self.on_event(
                BotAudioChunkEvent(
                    session_id=sid,
                    turn_id=self.handle.turn_id,
                    audio=audio_bytes,
                )
            )

        elif etype == "response.audio.done":
            self._bot_speaking = False
            await self.on_event(
                TurnStateEvent(
                    session_id=sid, state=TurnState.IDLE, turn_id=self.handle.turn_id
                )
            )

        # --- Response text (for transcript display) ---
        elif etype == "response.audio_transcript.delta":
            delta = msg.get("delta", "")
            await self.on_event(
                TranscriptPartialEvent(
                    session_id=sid,
                    turn_id=self.handle.turn_id,
                    text=delta,
                    is_final=False,
                )
            )

        elif etype == "response.audio_transcript.done":
            transcript = msg.get("transcript", "")
            await self.on_event(
                TranscriptFinalEvent(
                    session_id=sid,
                    turn_id=self.handle.turn_id,
                    text=transcript,
                )
            )

        # --- Errors ---
        elif etype == "error":
            error = msg.get("error", {})
            await self.on_event(
                ErrorEvent(
                    session_id=sid,
                    code=error.get("code", "realtime_error"),
                    message=error.get("message", str(error)),
                    recoverable=True,
                )
            )

        # --- Rate limits / unknown ---
        elif etype == "rate_limits.updated":
            pass  # Log if needed
        elif etype in ("session.created", "session.updated"):
            logger.debug("Realtime session event: %s", etype)
        else:
            logger.debug("Unhandled Realtime event: %s", etype)


class RealtimeBackend(VoiceBackend):
    """OpenAI Realtime API backend — natural-first path.

    Delegates VAD, endpointing, ASR, reasoning, and TTS to OpenAI.
    Translates all events to the unified VoiceEvent protocol.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, _RealtimeSession] = {}

    async def start_session(
        self,
        session_id: str,
        config: dict[str, Any],
        on_event: EventCallback,
    ) -> SessionHandle:
        handle = SessionHandle(session_id)
        session = _RealtimeSession(handle, on_event)
        self._sessions[session_id] = session
        await session.connect()
        return handle

    async def send_audio(self, session_id: str, audio: bytes) -> None:
        session = self._sessions.get(session_id)
        if session:
            await session.send_audio(audio)

    async def interrupt(self, session_id: str) -> None:
        session = self._sessions.get(session_id)
        if session:
            await session.interrupt()

    async def end_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
