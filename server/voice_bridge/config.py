"""Configuration via environment variables with sensible defaults."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic_settings import BaseSettings


class BackendType(str, Enum):
    REALTIME = "realtime"
    CASCADE = "cascade"


class Settings(BaseSettings):
    """All settings are configurable via environment variables or .env file."""

    # --- API Keys ---
    openai_api_key: str = ""

    # --- Backend ---
    voice_backend: BackendType = BackendType.REALTIME

    # --- OpenAI Realtime ---
    openai_realtime_model: str = "gpt-4o-realtime-preview"
    openai_realtime_voice: str = "alloy"

    # --- Cascade ---
    openai_asr_model: str = "gpt-4o-transcribe"
    openai_tts_model: str = "gpt-4o-mini-tts"
    openai_tts_voice: str = "alloy"
    openai_chat_model: str = "gpt-4o"

    # --- Audio ---
    sample_rate: int = 24000
    channels: int = 1
    frame_duration_ms: int = 20

    # --- VAD / Endpointing ---
    vad_threshold: float = 0.5
    silence_duration_ms: int = 600
    barge_in_enabled: bool = True

    # --- Server ---
    server_host: str = "0.0.0.0"
    server_port: int = 8000
    log_level: Literal["debug", "info", "warning", "error"] = "info"

    # --- Telemetry ---
    otel_enabled: bool = True
    otel_exporter: Literal["console", "otlp"] = "console"

    # --- Derived ---
    @property
    def frame_size(self) -> int:
        """Number of samples per audio frame."""
        return self.sample_rate * self.frame_duration_ms // 1000

    @property
    def bytes_per_frame(self) -> int:
        """Bytes per frame assuming 16-bit PCM."""
        return self.frame_size * 2 * self.channels

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
    }


# Singleton — import this from anywhere
settings = Settings()
