"""Dialogue Orchestrator — central coordinator for a voice session.

Owns the session lifecycle:
- Routes audio to the active backend
- Manages turn state machine
- Handles barge-in signaling
- Emits events to connected clients
- Records timing metrics (R-EVAL-01)

The orchestrator is backend-agnostic: it works identically whether
the backend is Realtime or Cascade.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Coroutine
from uuid import uuid4

from voice_bridge.backends.base import EventCallback, SessionHandle, VoiceBackend
from voice_bridge.backends.cascade import CascadeBackend
from voice_bridge.backends.realtime import RealtimeBackend
from voice_bridge.config import BackendType, settings
from voice_bridge.models import (
    BargeInAckEvent,
    BargeInEvent,
    TurnState,
    TurnStateEvent,
    VoiceEvent,
    _now_ms,
)

logger = logging.getLogger(__name__)


# Type for client-side event sender (WebSocket send, etc.)
ClientSender = Callable[[VoiceEvent], Coroutine[Any, Any, None]]


class Session:
    """Represents one active voice conversation session."""

    def __init__(
        self,
        session_id: str,
        backend: VoiceBackend,
        client_sender: ClientSender,
    ) -> None:
        self.session_id = session_id
        self.backend = backend
        self.client_sender = client_sender
        self.handle: SessionHandle | None = None
        self.state = TurnState.IDLE
        self.created_at_ms = _now_ms()

    async def start(self, config: dict[str, Any] | None = None) -> None:
        """Initialize backend session."""
        self.handle = await self.backend.start_session(
            session_id=self.session_id,
            config=config or {},
            on_event=self._on_backend_event,
        )
        logger.info("Session %s started (backend: %s)", self.session_id, type(self.backend).__name__)

    async def send_audio(self, audio: bytes) -> None:
        """Forward audio chunk to the backend."""
        await self.backend.send_audio(self.session_id, audio)

    async def handle_barge_in(self) -> None:
        """Handle client-side barge-in signal."""
        if self.state == TurnState.BOT_SPEAKING:
            await self.backend.interrupt(self.session_id)
            self.state = TurnState.IDLE

    async def close(self) -> None:
        """End the session."""
        await self.backend.end_session(self.session_id)
        logger.info("Session %s closed", self.session_id)

    async def _on_backend_event(self, event: VoiceEvent) -> None:
        """Handle events from the backend — update state and forward to client."""
        # Update local state tracking
        if isinstance(event, TurnStateEvent):
            self.state = event.state

        # Forward all events to the connected client
        try:
            await self.client_sender(event)
        except Exception:
            logger.exception("Failed to send event to client in session %s", self.session_id)


class Orchestrator:
    """Manages all active voice sessions.

    Responsibilities:
    - Create/destroy sessions
    - Select backend based on configuration
    - Route audio and control signals to the right session
    - Provide session lookup for transport layers
    """

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._backends: dict[BackendType, VoiceBackend] = {}

    def _get_backend(self, backend_type: BackendType | None = None) -> VoiceBackend:
        """Get or create a backend instance."""
        bt = backend_type or settings.voice_backend
        if bt not in self._backends:
            if bt == BackendType.REALTIME:
                self._backends[bt] = RealtimeBackend()
            elif bt == BackendType.CASCADE:
                self._backends[bt] = CascadeBackend()
            else:
                raise ValueError(f"Unknown backend type: {bt}")
        return self._backends[bt]

    async def create_session(
        self,
        client_sender: ClientSender,
        config: dict[str, Any] | None = None,
    ) -> Session:
        """Create a new voice session.

        Args:
            client_sender: Async callable to send events back to the client.
            config: Optional session config (e.g., backend override, voice choice).

        Returns:
            The initialized Session.
        """
        session_id = uuid4().hex[:16]

        # Allow per-session backend override
        backend_type_str = (config or {}).get("backend")
        backend_type = BackendType(backend_type_str) if backend_type_str else None
        backend = self._get_backend(backend_type)

        session = Session(
            session_id=session_id,
            backend=backend,
            client_sender=client_sender,
        )
        self._sessions[session_id] = session
        await session.start(config)

        logger.info(
            "Orchestrator: session %s created (%d active)",
            session_id,
            len(self._sessions),
        )
        return session

    def get_session(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    async def close_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
            logger.info(
                "Orchestrator: session %s closed (%d remaining)",
                session_id,
                len(self._sessions),
            )

    async def close_all(self) -> None:
        """Shut down all sessions (used at server shutdown)."""
        for sid in list(self._sessions.keys()):
            await self.close_session(sid)

    @property
    def active_session_count(self) -> int:
        return len(self._sessions)
