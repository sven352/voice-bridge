"""Voice Bridge — FastAPI application entrypoint.

Provides:
- WebSocket endpoint for voice sessions (/api/ws)
- WebRTC signaling endpoints (/api/webrtc/offer)
- Health check (/api/health)
- Session info (/api/sessions)
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from voice_bridge.config import settings
from voice_bridge.dialogue.orchestrator import Orchestrator
from voice_bridge.telemetry.tracing import get_tracer
from voice_bridge.transport.webrtc import WebRTCTransport
from voice_bridge.transport.websocket import WebSocketTransport

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Shared state
# ---------------------------------------------------------------------------
orchestrator = Orchestrator()
ws_transport = WebSocketTransport(orchestrator)
webrtc_transport = WebRTCTransport(orchestrator)


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup and shutdown hooks."""
    logger.info("Voice Bridge starting (backend: %s)", settings.voice_backend.value)
    logger.info("Server: %s:%d", settings.server_host, settings.server_port)

    # Init telemetry
    get_tracer()

    yield

    # Shutdown
    logger.info("Voice Bridge shutting down")
    await orchestrator.close_all()
    await webrtc_transport.close_all()


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Voice Bridge",
    version="0.1.0",
    description="Real-time audio chat interface",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Health & info endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "backend": settings.voice_backend.value}


@app.get("/api/sessions")
async def sessions() -> dict[str, int]:
    return {"active_sessions": orchestrator.active_session_count}


@app.get("/api/config")
async def config() -> dict[str, str | int | bool]:
    return {
        "backend": settings.voice_backend.value,
        "sample_rate": settings.sample_rate,
        "frame_duration_ms": settings.frame_duration_ms,
        "barge_in_enabled": settings.barge_in_enabled,
        "otel_enabled": settings.otel_enabled,
    }


# ---------------------------------------------------------------------------
# WebSocket voice endpoint
# ---------------------------------------------------------------------------
@app.websocket("/api/ws")
async def websocket_voice(ws: WebSocket) -> None:
    """Main WebSocket endpoint for voice sessions.

    Protocol:
    - Send binary frames for PCM16 audio (24kHz, mono, 16-bit)
    - Send JSON text frames for control messages
    - Receive binary frames for bot audio
    - Receive JSON text frames for events (transcripts, state changes)
    """
    await ws_transport.handle_connection(ws)


# ---------------------------------------------------------------------------
# WebRTC signaling endpoints
# ---------------------------------------------------------------------------
class SDPOffer(BaseModel):
    sdp: str
    type: str = "offer"


class SDPAnswer(BaseModel):
    sdp: str
    type: str
    session_id: str


@app.post("/api/webrtc/offer", response_model=SDPAnswer)
async def webrtc_offer(offer: SDPOffer) -> SDPAnswer:
    """Exchange SDP offer/answer to establish a WebRTC session.

    The client sends an SDP offer, and receives an answer + session_id.
    Audio flows over the WebRTC peer connection after this.
    """
    result = await webrtc_transport.handle_offer(offer.sdp, offer.type)
    return SDPAnswer(**result)
