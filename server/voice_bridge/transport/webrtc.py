"""WebRTC transport — low-latency audio via aiortc.

Provides WebRTC signaling endpoints (SDP offer/answer, ICE candidates)
and bridges incoming/outgoing audio tracks to the voice backend.

This is the primary transport for browser clients, offering:
- Sub-100ms audio round-trip (vs ~200-500ms via WebSocket)
- Built-in Opus codec (adaptive bitrate, packet loss concealment)
- SRTP + DTLS-SRTP encryption (R-PRIV-01)
- NAT traversal via ICE/STUN/TURN
"""

from __future__ import annotations

import asyncio
import fractions
import logging
import time
from typing import Any

import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, MediaStreamTrack
from aiortc.contrib.media import MediaRelay
from av import AudioFrame

from voice_bridge.config import settings
from voice_bridge.dialogue.orchestrator import Orchestrator, Session
from voice_bridge.models import BotAudioChunkEvent, VoiceEvent

logger = logging.getLogger(__name__)

AUDIO_PTIME = 0.020  # 20ms per frame
AUDIO_SAMPLE_RATE = 24000
AUDIO_SAMPLES_PER_FRAME = int(AUDIO_SAMPLE_RATE * AUDIO_PTIME)


class BotAudioTrack(MediaStreamTrack):
    """An audio track that plays bot response audio.

    Pulls audio chunks from a queue filled by the backend's event stream.
    When no audio is available, outputs silence frames.
    """

    kind = "audio"

    def __init__(self) -> None:
        super().__init__()
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=100)
        self._buffer = bytearray()
        self._timestamp = 0
        self._start = time.time()

    def enqueue_audio(self, audio: bytes) -> None:
        """Add bot audio to the playback queue."""
        try:
            self._queue.put_nowait(audio)
        except asyncio.QueueFull:
            logger.warning("Bot audio queue full, dropping chunk")

    def clear_queue(self) -> None:
        """Clear all queued audio (for barge-in)."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        self._buffer.clear()

    async def recv(self) -> AudioFrame:
        """Produce the next audio frame for the WebRTC track.

        Called by aiortc at regular intervals (~20ms).
        """
        bytes_needed = AUDIO_SAMPLES_PER_FRAME * 2  # 16-bit = 2 bytes per sample

        # Fill buffer from queue
        while len(self._buffer) < bytes_needed:
            try:
                chunk = self._queue.get_nowait()
                self._buffer.extend(chunk)
            except asyncio.QueueEmpty:
                # No audio available — output silence
                silence = bytes(bytes_needed - len(self._buffer))
                self._buffer.extend(silence)
                break

        # Extract one frame
        frame_bytes = bytes(self._buffer[:bytes_needed])
        self._buffer = self._buffer[bytes_needed:]

        # Create AudioFrame
        audio_np = np.frombuffer(frame_bytes, dtype=np.int16).reshape(1, -1)
        frame = AudioFrame.from_ndarray(audio_np, format="s16", layout="mono")
        frame.sample_rate = AUDIO_SAMPLE_RATE
        frame.pts = self._timestamp
        frame.time_base = fractions.Fraction(1, AUDIO_SAMPLE_RATE)
        self._timestamp += AUDIO_SAMPLES_PER_FRAME

        return frame


class WebRTCSession:
    """Manages one WebRTC peer connection + voice session."""

    def __init__(
        self,
        pc: RTCPeerConnection,
        session: Session,
        bot_track: BotAudioTrack,
    ) -> None:
        self.pc = pc
        self.session = session
        self.bot_track = bot_track

    async def close(self) -> None:
        await self.pc.close()


class WebRTCTransport:
    """Manages WebRTC signaling and audio bridging.

    Usage from FastAPI:
        transport = WebRTCTransport(orchestrator)

        # POST /api/session/offer
        answer = await transport.handle_offer(sdp_offer, sdp_type)

        # POST /api/session/ice (if using trickle ICE)
        await transport.handle_ice_candidate(session_id, candidate)
    """

    def __init__(self, orchestrator: Orchestrator) -> None:
        self._orchestrator = orchestrator
        self._sessions: dict[str, WebRTCSession] = {}

    async def handle_offer(
        self, sdp: str, sdp_type: str = "offer"
    ) -> dict[str, Any]:
        """Process an SDP offer and return an answer.

        Returns:
            Dict with 'sdp', 'type', and 'session_id'.
        """
        pc = RTCPeerConnection()
        bot_track = BotAudioTrack()

        # Add bot audio track to the peer connection
        pc.addTrack(bot_track)

        # Create voice session
        async def send_event(event: VoiceEvent) -> None:
            if isinstance(event, BotAudioChunkEvent):
                bot_track.enqueue_audio(event.audio)
            # Other events can be sent via data channel (future enhancement)

        session = await self._orchestrator.create_session(
            client_sender=send_event,
        )

        webrtc_session = WebRTCSession(pc, session, bot_track)
        self._sessions[session.session_id] = webrtc_session

        # Handle incoming audio track from user
        @pc.on("track")
        async def on_track(track: MediaStreamTrack) -> None:
            if track.kind != "audio":
                return
            logger.info("Received user audio track for session %s", session.session_id)
            asyncio.create_task(self._process_incoming_audio(session, track))

        @pc.on("connectionstatechange")
        async def on_state_change() -> None:
            state = pc.connectionState
            logger.info("WebRTC state for %s: %s", session.session_id, state)
            if state in ("failed", "closed", "disconnected"):
                await self.close_session(session.session_id)

        # Process SDP
        offer = RTCSessionDescription(sdp=sdp, type=sdp_type)
        await pc.setRemoteDescription(offer)
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)

        return {
            "sdp": pc.localDescription.sdp,
            "type": pc.localDescription.type,
            "session_id": session.session_id,
        }

    async def _process_incoming_audio(
        self, session: Session, track: MediaStreamTrack
    ) -> None:
        """Read audio frames from the user's WebRTC track and feed to the backend."""
        try:
            while True:
                frame = await track.recv()

                # Convert AudioFrame to PCM16 bytes
                audio_np = frame.to_ndarray()
                if audio_np.dtype != np.int16:
                    audio_np = (audio_np * 32768).astype(np.int16)
                if len(audio_np.shape) > 1:
                    audio_np = audio_np[0]  # Take first channel

                audio_bytes = audio_np.tobytes()
                await session.send_audio(audio_bytes)

        except Exception:
            logger.debug("Audio track ended for session %s", session.session_id)

    async def close_session(self, session_id: str) -> None:
        ws = self._sessions.pop(session_id, None)
        if ws:
            await ws.close()
            await self._orchestrator.close_session(session_id)

    async def close_all(self) -> None:
        for sid in list(self._sessions.keys()):
            await self.close_session(sid)
