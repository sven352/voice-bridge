"""WebSocket transport — fallback transport for voice sessions.

Handles binary audio frames (PCM16) and JSON control messages
over a single WebSocket connection. Simpler than WebRTC but
higher latency in typical browser scenarios.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from voice_bridge.dialogue.orchestrator import Orchestrator, Session
from voice_bridge.models import (
    AudioChunkEvent,
    BargeInEvent,
    BotAudioChunkEvent,
    EventType,
    TranscriptFinalEvent,
    TranscriptPartialEvent,
    TurnStateEvent,
    VoiceEvent,
)

logger = logging.getLogger(__name__)


class WebSocketTransport:
    """Manages WebSocket voice sessions.

    Protocol:
    - Binary frames: raw PCM16 audio (client → server and server → client)
    - Text frames: JSON control messages

    See shared/protocol.md for the full event spec.
    """

    def __init__(self, orchestrator: Orchestrator) -> None:
        self._orchestrator = orchestrator

    async def handle_connection(self, ws: WebSocket) -> None:
        """Handle a complete WebSocket lifecycle for one voice session."""
        await ws.accept()
        session: Session | None = None

        try:
            # Create session with sender that writes to this WebSocket
            async def send_event(event: VoiceEvent) -> None:
                await self._send_event(ws, event)

            session = await self._orchestrator.create_session(
                client_sender=send_event,
            )

            # Send session ID to client
            await ws.send_json(
                {"type": "session_created", "session_id": session.session_id}
            )

            logger.info("WebSocket session %s connected", session.session_id)

            # Main receive loop
            while True:
                message = await ws.receive()

                if message.get("type") == "websocket.disconnect":
                    break

                # Binary frame = audio chunk
                if "bytes" in message and message["bytes"]:
                    audio_bytes = message["bytes"]
                    await session.send_audio(audio_bytes)

                # Text frame = JSON control message
                elif "text" in message and message["text"]:
                    await self._handle_json_message(
                        session, json.loads(message["text"])
                    )

        except WebSocketDisconnect:
            logger.info("WebSocket disconnected for session %s",
                       session.session_id if session else "unknown")
        except Exception:
            logger.exception("WebSocket error")
        finally:
            if session:
                await self._orchestrator.close_session(session.session_id)

    async def _handle_json_message(
        self, session: Session, data: dict[str, Any]
    ) -> None:
        """Process a JSON control message from the client."""
        msg_type = data.get("type", "")

        if msg_type == "barge_in":
            await session.handle_barge_in()

        elif msg_type == "session_end":
            await self._orchestrator.close_session(session.session_id)

        elif msg_type == "config_update":
            # Future: runtime config updates
            logger.debug("Config update received: %s", data)

        else:
            logger.warning("Unknown message type: %s", msg_type)

    async def _send_event(self, ws: WebSocket, event: VoiceEvent) -> None:
        """Send a VoiceEvent to the client over WebSocket."""
        try:
            if isinstance(event, BotAudioChunkEvent):
                # Send bot audio as binary frame for efficiency
                await ws.send_bytes(event.audio)
            else:
                # Send other events as JSON
                data = event.model_dump(mode="json", exclude={"audio"})
                # Encode any remaining bytes fields as base64
                await ws.send_json(data)
        except Exception:
            logger.debug("Failed to send event to WebSocket (may be disconnected)")
