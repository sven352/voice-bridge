/**
 * Event types matching the server protocol (shared/protocol.md).
 */

export type TurnState = "idle" | "user_speaking" | "thinking" | "bot_speaking";

export interface TranscriptPartial {
  type: "transcript_partial";
  session_id: string;
  turn_id: number;
  text: string;
  is_final: boolean;
  stability: number;
  committed_index: number;
}

export interface TranscriptFinal {
  type: "transcript_final";
  session_id: string;
  turn_id: number;
  text: string;
}

export interface TurnStateEvent {
  type: "turn_state";
  session_id: string;
  turn_id: number;
  state: TurnState;
}

export interface BargeInAck {
  type: "barge_in_ack";
  session_id: string;
  stopped_turn_id: number;
}

export interface SessionCreated {
  type: "session_created";
  session_id: string;
}

export interface ErrorEvent {
  type: "error";
  code: string;
  message: string;
  recoverable: boolean;
}

export type ServerEvent =
  | TranscriptPartial
  | TranscriptFinal
  | TurnStateEvent
  | BargeInAck
  | SessionCreated
  | ErrorEvent;

/**
 * Audio configuration matching server settings.
 */
export const AUDIO_CONFIG = {
  sampleRate: 24000,
  channels: 1,
  frameDurationMs: 20,
  get frameSize() {
    return this.sampleRate * this.frameDurationMs / 1000;
  },
  get bytesPerFrame() {
    return this.frameSize * 2; // 16-bit = 2 bytes per sample
  },
} as const;

export const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/api/ws";
export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
