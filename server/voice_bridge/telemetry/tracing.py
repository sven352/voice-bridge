"""OpenTelemetry tracing setup for Voice Bridge.

Instruments every critical pipeline stage so that TTFA, barge-in stop time,
ASR partial latency, and all other R-EVAL-01 metrics are measurable.

Usage:
    from voice_bridge.telemetry.tracing import tracer
    with tracer.start_as_current_span("asr_partial") as span:
        span.set_attribute("session_id", session_id)
        span.set_attribute("latency_ms", latency)
        ...
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Generator

from voice_bridge.config import settings

logger = logging.getLogger(__name__)

# Lazy initialization to avoid import-time side effects
_tracer = None
_metrics_initialized = False


def _init_telemetry() -> Any:
    """Initialize OpenTelemetry tracing if enabled."""
    global _tracer, _metrics_initialized

    if not settings.otel_enabled:
        return None

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
        )
        from opentelemetry.sdk.resources import Resource

        resource = Resource.create(
            {
                "service.name": "voice-bridge",
                "service.version": "0.1.0",
            }
        )

        provider = TracerProvider(resource=resource)

        if settings.otel_exporter == "console":
            processor = BatchSpanProcessor(ConsoleSpanExporter())
        elif settings.otel_exporter == "otlp":
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )
            processor = BatchSpanProcessor(OTLPSpanExporter())
        else:
            processor = BatchSpanProcessor(ConsoleSpanExporter())

        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)

        _tracer = trace.get_tracer("voice_bridge", "0.1.0")
        _metrics_initialized = True
        logger.info("OpenTelemetry tracing initialized (exporter: %s)", settings.otel_exporter)
        return _tracer

    except ImportError:
        logger.warning("OpenTelemetry packages not installed, tracing disabled")
        return None
    except Exception:
        logger.exception("Failed to initialize OpenTelemetry")
        return None


def get_tracer() -> Any:
    """Get the OpenTelemetry tracer (lazy init)."""
    global _tracer
    if _tracer is None and settings.otel_enabled:
        _init_telemetry()
    return _tracer


class NoOpSpan:
    """Fallback when tracing is disabled."""

    def set_attribute(self, key: str, value: Any) -> None:
        pass

    def set_status(self, *args: Any, **kwargs: Any) -> None:
        pass

    def record_exception(self, exc: Exception) -> None:
        pass

    def __enter__(self) -> "NoOpSpan":
        return self

    def __exit__(self, *args: Any) -> None:
        pass


@contextmanager
def trace_span(
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Generator[Any, None, None]:
    """Create a tracing span with optional attributes.

    Falls back to a no-op if tracing is disabled.

    Usage:
        with trace_span("tts_synthesis", {"session_id": sid, "text_length": len(text)}):
            ...
    """
    tracer = get_tracer()
    if tracer is None:
        yield NoOpSpan()
        return

    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        yield span


# Convenience functions for common spans

def trace_ttfa(session_id: str, turn_id: int, ttfa_ms: int) -> None:
    """Record time-to-first-audio metric."""
    with trace_span("ttfa", {
        "session_id": session_id,
        "turn_id": turn_id,
        "ttfa_ms": ttfa_ms,
        "within_budget": ttfa_ms <= 400,
    }):
        pass
    logger.info("TTFA: session=%s turn=%d ttfa_ms=%d", session_id, turn_id, ttfa_ms)


def trace_barge_in(session_id: str, turn_id: int, stop_ms: int) -> None:
    """Record barge-in stop time metric."""
    with trace_span("barge_in_stop", {
        "session_id": session_id,
        "turn_id": turn_id,
        "barge_stop_ms": stop_ms,
        "within_budget": stop_ms <= 250,
    }):
        pass
    logger.info("Barge-in: session=%s turn=%d stop_ms=%d", session_id, turn_id, stop_ms)


def trace_asr_partial(session_id: str, turn_id: int, latency_ms: int) -> None:
    """Record ASR first partial latency."""
    with trace_span("asr_first_partial", {
        "session_id": session_id,
        "turn_id": turn_id,
        "partial_latency_ms": latency_ms,
    }):
        pass


def trace_eou(session_id: str, turn_id: int, delay_ms: int) -> None:
    """Record end-of-utterance detection delay."""
    with trace_span("eou_detection", {
        "session_id": session_id,
        "turn_id": turn_id,
        "eou_delay_ms": delay_ms,
    }):
        pass
