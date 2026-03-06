"""Tests for the dialogue orchestrator and session lifecycle."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from voice_bridge.backends.base import SessionHandle, VoiceBackend
from voice_bridge.dialogue.orchestrator import Orchestrator, Session
from voice_bridge.models import TurnState, TurnStateEvent, VoiceEvent


class FakeBackend(VoiceBackend):
    """In-memory backend that doesn't connect to any external service."""

    async def start_session(self, session_id, config, on_event):
        return SessionHandle(session_id=session_id)

    async def send_audio(self, session_id, audio_bytes):
        pass

    async def interrupt(self, session_id):
        pass

    async def end_session(self, session_id):
        pass


class TestOrchestrator:
    """Test session management and event routing."""

    @pytest.fixture
    def orchestrator(self):
        orch = Orchestrator()
        # Patch _get_backend to always return our fake
        orch._get_backend = MagicMock(return_value=FakeBackend())
        return orch

    @pytest.fixture
    def collected_events(self):
        return []

    async def _make_sender(self, events: list):
        async def sender(event: VoiceEvent) -> None:
            events.append(event)

        return sender

    async def test_create_session(self, orchestrator, collected_events):
        sender = await self._make_sender(collected_events)
        session = await orchestrator.create_session(client_sender=sender)

        assert session.session_id
        assert session.state == TurnState.IDLE
        assert orchestrator.active_session_count == 1

    async def test_close_session(self, orchestrator, collected_events):
        sender = await self._make_sender(collected_events)
        session = await orchestrator.create_session(client_sender=sender)
        sid = session.session_id

        await orchestrator.close_session(sid)
        assert orchestrator.active_session_count == 0
        assert orchestrator.get_session(sid) is None

    async def test_close_all(self, orchestrator, collected_events):
        sender = await self._make_sender(collected_events)
        await orchestrator.create_session(client_sender=sender)
        await orchestrator.create_session(client_sender=sender)

        assert orchestrator.active_session_count == 2
        await orchestrator.close_all()
        assert orchestrator.active_session_count == 0

    async def test_get_session(self, orchestrator, collected_events):
        sender = await self._make_sender(collected_events)
        session = await orchestrator.create_session(client_sender=sender)

        found = orchestrator.get_session(session.session_id)
        assert found is session

        assert orchestrator.get_session("nonexistent") is None
