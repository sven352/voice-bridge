# Voice Bridge Event Protocol

This document defines the JSON event protocol used between client and server
over both WebRTC data channel and WebSocket transport.

## Message Envelope

All messages follow this envelope:

```json
{
  "type": "event_type",
  "session_id": "uuid",
  "turn_id": 42,
  "timestamp_ms": 1709567123456,
  "payload": { ... }
}
```

## Client → Server Events

### `audio_chunk`
Binary frame: raw PCM16 audio at 24kHz mono. No JSON wrapping for binary audio.

### `barge_in`
```json
{ "type": "barge_in", "timestamp_ms": 1709567123456 }
```
Client-side VAD detected user speech while bot is playing audio.

### `session_start`
```json
{ "type": "session_start", "config": { "backend": "realtime|cascade", "voice": "alloy" } }
```

### `session_end`
```json
{ "type": "session_end" }
```

## Server → Client Events

### `transcript_partial`
```json
{
  "type": "transcript_partial",
  "text": "I need a restaurant",
  "is_final": false,
  "stability": 0.85,
  "committed_index": 3
}
```

### `bot_audio_chunk`
Binary frame: PCM16 audio at 24kHz mono.

### `turn_state`
```json
{
  "type": "turn_state",
  "state": "user_speaking|thinking|bot_speaking|idle",
  "turn_id": 42
}
```

### `barge_in_ack`
```json
{ "type": "barge_in_ack", "stopped_turn_id": 41 }
```

### `error`
```json
{ "type": "error", "code": "asr_timeout", "message": "...", "recoverable": true }
```
