"""Pydantic event models shared across all components.

These map directly to the wire protocol defined in shared/protocol.md.
Every event flowing through the system is one of these types.
"""

from __future__ import annotations

import time
from enum import Enum
from typing import Any, Literal, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _now_ms() -> int:
    return int(time.time() * 1000)


def _new_id() -> str:
    return uuid4().hex[:12]


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class TurnState(str, Enum):
    IDLE = "idle"
    USER_SPEAKING = "user_speaking"
    THINKING = "thinking"
    BOT_SPEAKING = "bot_speaking"


class EventType(str, Enum):
    # Client → Server
    SESSION_START = "session_start"
    SESSION_END = "session_end"
    AUDIO_CHUNK = "audio_chunk"
    BARGE_IN = "barge_in"

    # Server → Client
    TRANSCRIPT_PARTIAL = "transcript_partial"
    TRANSCRIPT_FINAL = "transcript_final"
    BOT_AUDIO_CHUNK = "bot_audio_chunk"
    TURN_STATE = "turn_state"
    BARGE_IN_ACK = "barge_in_ack"
    ERROR = "error"

    # Internal (server-only, not sent to client)
    VAD_SPEECH_START = "vad_speech_start"
    VAD_SPEECH_END = "vad_speech_end"
    EOU_DETECTED = "eou_detected"
    LLM_FIRST_TOKEN = "llm_first_token"
    TTS_FIRST_CHUNK = "tts_first_chunk"
    CANCEL = "cancel"


# ---------------------------------------------------------------------------
# Base event
# ---------------------------------------------------------------------------
class VoiceEvent(BaseModel):
    """Base class for all voice events."""

    type: EventType
    session_id: str = ""
    turn_id: int = 0
    timestamp_ms: int = Field(default_factory=_now_ms)
    event_id: str = Field(default_factory=_new_id)


# ---------------------------------------------------------------------------
# Client → Server
# ---------------------------------------------------------------------------
class SessionStartEvent(VoiceEvent):
    type: EventType = EventType.SESSION_START
    config: dict[str, Any] = Field(default_factory=dict)


class SessionEndEvent(VoiceEvent):
    type: EventType = EventType.SESSION_END


class AudioChunkEvent(VoiceEvent):
    """Carries raw PCM16 audio bytes. The `audio` field is base64 for JSON
    transport or raw bytes for binary frames."""

    type: EventType = EventType.AUDIO_CHUNK
    audio: bytes = b""


class BargeInEvent(VoiceEvent):
    type: EventType = EventType.BARGE_IN


# ---------------------------------------------------------------------------
# Server → Client
# ---------------------------------------------------------------------------
class TranscriptPartialEvent(VoiceEvent):
    type: EventType = EventType.TRANSCRIPT_PARTIAL
    text: str = ""
    is_final: bool = False
    stability: float = 1.0
    committed_index: int = 0  # words up to this index are "stable"


class TranscriptFinalEvent(VoiceEvent):
    type: EventType = EventType.TRANSCRIPT_FINAL
    text: str = ""


class BotAudioChunkEvent(VoiceEvent):
    type: EventType = EventType.BOT_AUDIO_CHUNK
    audio: bytes = b""


class TurnStateEvent(VoiceEvent):
    type: EventType = EventType.TURN_STATE
    state: TurnState = TurnState.IDLE


class BargeInAckEvent(VoiceEvent):
    type: EventType = EventType.BARGE_IN_ACK
    stopped_turn_id: int = 0


class ErrorEvent(VoiceEvent):
    type: EventType = EventType.ERROR
    code: str = "unknown"
    message: str = ""
    recoverable: bool = True


# ---------------------------------------------------------------------------
# Internal events (not serialized to client)
# ---------------------------------------------------------------------------
class VADSpeechStartEvent(VoiceEvent):
    type: EventType = EventType.VAD_SPEECH_START


class VADSpeechEndEvent(VoiceEvent):
    type: EventType = EventType.VAD_SPEECH_END


class EOUDetectedEvent(VoiceEvent):
    type: EventType = EventType.EOU_DETECTED
    eou_delay_ms: int = 0  # time since last voiced frame


class CancelEvent(VoiceEvent):
    type: EventType = EventType.CANCEL
    reason: str = "barge_in"


# ---------------------------------------------------------------------------
# Telemetry-specific timing record
# ---------------------------------------------------------------------------
class TimingRecord(BaseModel):
    """Attached to a turn for R-EVAL-01 instrumentation."""

    session_id: str = ""
    turn_id: int = 0
    eou_delay_ms: Optional[int] = None
    asr_first_partial_ms: Optional[int] = None
    llm_first_token_ms: Optional[int] = None
    tts_first_chunk_ms: Optional[int] = None
    ttfa_ms: Optional[int] = None
    barge_in_stop_ms: Optional[int] = None
