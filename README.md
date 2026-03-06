# Voice Bridge

A low-latency, full-duplex voice chat interface that feels like a human conversation. Built with a dual-backend architecture supporting both OpenAI's Realtime API (speech-to-speech) and a modular Cascade pipeline (VAD → ASR → LLM → TTS).

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│  Browser Client (React / Next.js)                        │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │ AudioWorklet  │  │ useVoiceHook │  │ UI Components │  │
│  │ (capture/play)│  │ (WS/WebRTC)  │  │ (transcript,  │  │
│  └──────┬───────┘  └──────┬───────┘  │  visualizer)  │  │
│         │                  │          └───────────────┘  │
└─────────┼──────────────────┼────────────────────────────┘
          │  PCM16 24kHz     │  JSON events
          ▼                  ▼
┌──────────────────────────────────────────────────────────┐
│  FastAPI Server (Python / asyncio)                       │
│  ┌────────────────────────────────────────────────────┐  │
│  │              Dialogue Orchestrator                  │  │
│  │  ┌──────────┐  ┌──────────┐  ┌─────────────────┐  │  │
│  │  │   Turn    │  │ Context  │  │  Session Mgmt   │  │  │
│  │  │  Policy   │  │  Window  │  │                 │  │  │
│  │  └──────────┘  └──────────┘  └─────────────────┘  │  │
│  └──────────────────────┬─────────────────────────────┘  │
│                         │                                │
│  ┌──────────────────────┼─────────────────────────────┐  │
│  │          VoiceBackend (abstract)                    │  │
│  │    ┌─────────────┐       ┌──────────────────┐      │  │
│  │    │  Realtime    │       │     Cascade      │      │  │
│  │    │  Backend     │       │  ┌───┐┌───┐┌───┐│      │  │
│  │    │ (speech-to-  │       │  │VAD││ASR││TTS││      │  │
│  │    │  speech, E2E)│       │  └───┘└───┘└───┘│      │  │
│  │    └─────────────┘       └──────────────────┘      │  │
│  └────────────────────────────────────────────────────┘  │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │  WebSocket    │  │   WebRTC     │  │  Telemetry    │  │
│  │  Transport    │  │  Transport   │  │  (OTel)       │  │
│  └──────────────┘  └──────────────┘  └───────────────┘  │
└──────────────────────────────────────────────────────────┘
```

## Key Features

- **Dual backend**: OpenAI Realtime API (lowest latency, speech-to-speech) or Cascade pipeline (modular, swappable components)
- **Full-duplex audio**: Simultaneous listening and speaking with barge-in support
- **Real-time transcripts**: Streaming partial + final transcription with hypothesis stabilization
- **Dual transport**: WebSocket (universal fallback) and WebRTC (lower latency via UDP)
- **Turn-taking policy**: Rule-based floor management with barge-in, continuation detection, and backchanneling
- **Floor-holding**: Filler audio ("Mm-hmm") for responses exceeding 700ms
- **Telemetry**: OpenTelemetry tracing for all pipeline stages (EoU → first audio latency)

## Requirements

- Python 3.11+
- Node.js 18+
- An OpenAI API key with access to:
  - `gpt-4o-realtime-preview` (Realtime backend)
  - `gpt-4o-mini` (Cascade LLM)
  - `gpt-4o-transcribe` (Cascade ASR)
  - `gpt-4o-mini-tts` (Cascade TTS)

## Quick Start

### 1. Clone & configure

```bash
git clone <repo-url> voice-bridge
cd voice-bridge
cp .env.example .env
# Edit .env and set your OPENAI_API_KEY
```

### 2. Install dependencies

```bash
make setup
```

Or manually:

```bash
# Server
cd server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Client
cd ../client
npm install
```

### 3. Run

Start the server and client in separate terminals:

```bash
# Terminal 1 — FastAPI server on :8000
make server

# Terminal 2 — Next.js client on :3000
make client
```

Open [http://localhost:3000](http://localhost:3000) and click **Start Conversation**.

## Configuration

All configuration is via environment variables (see [.env.example](.env.example)):

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | (required) | Your OpenAI API key |
| `VOICE_BACKEND` | `realtime` | Backend to use: `realtime` or `cascade` |
| `REALTIME_MODEL` | `gpt-4o-realtime-preview` | Model for Realtime backend |
| `CASCADE_LLM_MODEL` | `gpt-4o-mini` | LLM model for Cascade backend |
| `CASCADE_ASR_MODEL` | `gpt-4o-transcribe` | ASR model for Cascade backend |
| `CASCADE_TTS_MODEL` | `gpt-4o-mini-tts` | TTS model for Cascade backend |
| `VOICE_NAME` | `alloy` | Voice for TTS output |
| `SAMPLE_RATE` | `24000` | Audio sample rate (Hz) |
| `FRAME_DURATION_MS` | `20` | Audio frame duration |
| `VAD_THRESHOLD` | `0.5` | Voice activity detection threshold |
| `SILENCE_TIMEOUT_MS` | `600` | Silence before end-of-utterance |
| `ENABLE_TELEMETRY` | `false` | Enable OpenTelemetry tracing |

## Project Structure

```
voice-bridge/
├── .env.example          # Environment variable template
├── Makefile              # Dev commands
├── shared/
│   └── protocol.md       # Wire protocol specification
├── server/
│   ├── pyproject.toml    # Python package config
│   ├── voice_bridge/
│   │   ├── main.py           # FastAPI app + endpoints
│   │   ├── config.py         # Pydantic settings
│   │   ├── models/           # Event models (Pydantic)
│   │   ├── backends/         # VoiceBackend ABC + implementations
│   │   │   ├── base.py       # Abstract backend + SessionHandle
│   │   │   ├── realtime.py   # OpenAI Realtime API backend
│   │   │   └── cascade.py    # VAD→ASR→LLM→TTS pipeline
│   │   ├── audio/            # Audio processing + VAD
│   │   │   ├── vad.py        # Silero VAD wrapper
│   │   │   └── processing.py # PCM utils, gain normalization
│   │   ├── asr/              # Speech recognition
│   │   │   ├── base.py       # StreamingASR ABC
│   │   │   ├── openai_asr.py # OpenAI transcription
│   │   │   └── stabilizer.py # Hypothesis stabilization
│   │   ├── tts/              # Text-to-speech
│   │   │   ├── base.py       # StreamingTTS ABC
│   │   │   └── openai_tts.py # OpenAI TTS + filler generator
│   │   ├── dialogue/         # Conversation management
│   │   │   ├── orchestrator.py # Session lifecycle
│   │   │   ├── turn_policy.py  # Floor management rules
│   │   │   └── context.py      # Sliding window context
│   │   ├── transport/        # Network transport
│   │   │   ├── websocket.py  # WebSocket handler
│   │   │   └── webrtc.py     # WebRTC SDP + tracks
│   │   └── telemetry/        # Observability
│   │       └── tracing.py    # OpenTelemetry setup
│   └── tests/                # pytest test suite
├── client/
│   ├── package.json
│   └── src/
│       ├── app/              # Next.js app router
│       ├── lib/              # Audio utils + event types
│       ├── hooks/            # useVoiceSession hook
│       └── components/       # React UI components
```

## Development

```bash
make test        # Run Python tests
make test-cov    # Tests with coverage report
make lint        # Lint server + client
make format      # Auto-format Python code
make clean       # Remove build artifacts
make help        # Show all available targets
```

## Wire Protocol

See [shared/protocol.md](shared/protocol.md) for the full wire protocol specification.

**Audio frames** are sent as binary WebSocket messages (PCM16, 24kHz, mono, 960 bytes/frame).

**Control messages** are JSON text frames:

```json
{"type": "session.start", "session_id": "...", "config": {...}}
{"type": "transcript.partial", "text": "hello", "stability": 0.75}
{"type": "turn_state", "state": "bot_speaking"}
```

## Design Targets (SLOs)

| Metric | Target | Description |
|---|---|---|
| R-LAT-01 | ≤ 500ms | Time from end-of-utterance to first audio byte (TTFA) |
| R-LAT-02 | ≤ 120ms | Barge-in: user speech onset → bot audio stops |
| R-TURN-01 | < 2% | False endpoint rate (premature turn-taking) |
| R-TURN-02 | < 1% | Cut-off rate (bot interrupts user) |
| R-ASR-01 | < 5% | Partial transcript revoke rate |
| R-CTX-01 | ≥ 10 turns | Context window maintained in conversation |

## License

MIT
