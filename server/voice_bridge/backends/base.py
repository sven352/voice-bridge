"""Abstract VoiceBackend protocol.

Both the Realtime and Cascade backends implement this interface.
The dialogue orchestrator and transport layers only talk to this protocol,
never to a concrete backend directly.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Callable, Coroutine

from voice_bridge.models import VoiceEvent


# Type alias for the event callback
EventCallback = Callable[[VoiceEvent], Coroutine[Any, Any, None]]


class SessionHandle:
    """Lightweight handle returned by start_session.

    Holds per-session state the backend needs to track.
    """

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.turn_id: int = 0
        self.is_active: bool = True
        self._cancel_event: asyncio.Event = asyncio.Event()

    def next_turn(self) -> int:
        """Increment and return the new turn_id."""
        self.turn_id += 1
        return self.turn_id

    def request_cancel(self) -> None:
        """Signal cancellation to any running pipeline work."""
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    async def wait_for_cancel(self) -> None:
        await self._cancel_event.wait()


class VoiceBackend(ABC):
    """Abstract base for all voice backends.

    Lifecycle:
        1. start_session()  → SessionHandle
        2. send_audio()     → feed user audio chunks
        3. interrupt()      → cancel current bot output (barge-in)
        4. end_session()    → cleanup

    Events are pushed out via the callback registered in start_session.
    """

    @abstractmethod
    async def start_session(
        self,
        session_id: str,
        config: dict[str, Any],
        on_event: EventCallback,
    ) -> SessionHandle:
        """Initialize a voice session and start processing.

        Args:
            session_id: Unique session identifier.
            config: Session-level configuration overrides.
            on_event: Async callback invoked for every outbound event
                      (transcripts, bot audio, state changes, errors).

        Returns:
            A SessionHandle for subsequent calls.
        """
        ...

    @abstractmethod
    async def send_audio(self, session_id: str, audio: bytes) -> None:
        """Stream a chunk of user audio (PCM16, 24 kHz, mono) into the backend.

        Must be called frequently (every frame_duration_ms) for real-time processing.
        """
        ...

    @abstractmethod
    async def interrupt(self, session_id: str) -> None:
        """Signal that the user has barged in.

        The backend must:
        - Stop any bot audio generation/streaming immediately.
        - Cancel pending LLM / tool-call work.
        - Emit a BargeInAckEvent via the on_event callback.
        """
        ...

    @abstractmethod
    async def end_session(self, session_id: str) -> None:
        """Tear down the session and release resources."""
        ...
