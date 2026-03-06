"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AUDIO_CONFIG,
  WS_URL,
  type ServerEvent,
  type TurnState,
} from "@/lib/events";
import {
  float32ToPcm16,
  pcm16ToFloat32,
  CAPTURE_WORKLET_SOURCE,
  PLAYBACK_WORKLET_SOURCE,
} from "@/lib/audio";

export interface UseVoiceSessionOptions {
  /** Called when a transcript partial/final arrives */
  onTranscript?: (text: string, isFinal: boolean, turnId: number) => void;
  /** Called when turn state changes */
  onTurnState?: (state: TurnState, turnId: number) => void;
  /** Called on errors */
  onError?: (code: string, message: string) => void;
}

export interface VoiceSessionState {
  isConnected: boolean;
  isActive: boolean;
  turnState: TurnState;
  sessionId: string | null;
}

export function useVoiceSession(options: UseVoiceSessionOptions = {}) {
  const [state, setState] = useState<VoiceSessionState>({
    isConnected: false,
    isActive: false,
    turnState: "idle",
    sessionId: null,
  });

  const wsRef = useRef<WebSocket | null>(null);
  const captureCtxRef = useRef<AudioContext | null>(null);
  const playbackCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const captureNodeRef = useRef<AudioWorkletNode | null>(null);
  const playbackNodeRef = useRef<AudioWorkletNode | null>(null);
  const isSpeakingRef = useRef(false);

  // --- Audio setup ---

  const setupAudio = useCallback(async () => {
    // --- Capture context: use browser's native sample rate for mic compatibility,
    //     resample to 24 kHz inside the worklet processor ---
    const captureCtx = new AudioContext(); // native rate (typically 48 kHz)
    captureCtxRef.current = captureCtx;

    const captureBlob = new Blob([CAPTURE_WORKLET_SOURCE], {
      type: "application/javascript",
    });
    await captureCtx.audioWorklet.addModule(URL.createObjectURL(captureBlob));

    // Get mic stream with browser AEC/NS/AGC (R-AUDIO-01)
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: AUDIO_CONFIG.channels,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    streamRef.current = stream;

    // Capture worklet: mic → resample → PCM frames → WebSocket
    const source = captureCtx.createMediaStreamSource(stream);
    const captureNode = new AudioWorkletNode(captureCtx, "capture-processor", {
      processorOptions: { targetSampleRate: AUDIO_CONFIG.sampleRate },
    });
    captureNodeRef.current = captureNode;
    source.connect(captureNode);

    // --- Playback context: 24 kHz to match the server's PCM output ---
    const playbackCtx = new AudioContext({ sampleRate: AUDIO_CONFIG.sampleRate });
    playbackCtxRef.current = playbackCtx;

    const playbackBlob = new Blob([PLAYBACK_WORKLET_SOURCE], {
      type: "application/javascript",
    });
    await playbackCtx.audioWorklet.addModule(URL.createObjectURL(playbackBlob));

    const playbackNode = new AudioWorkletNode(playbackCtx, "playback-processor");
    playbackNodeRef.current = playbackNode;
    playbackNode.connect(playbackCtx.destination);

    return { captureCtx, playbackCtx, captureNode, playbackNode };
  }, []);

  // --- WebSocket connection ---

  const connect = useCallback(async () => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    // Check mic permission before starting
    try {
      // Some browsers support permissions.query for microphone
      if (navigator.permissions?.query) {
        const perm = await navigator.permissions.query({ name: "microphone" as PermissionName });
        if (perm.state === "denied") {
          options.onError?.(
            "mic_denied",
            "Microphone access is blocked. Please allow microphone access in your browser settings and reload the page."
          );
          return;
        }
      }
    } catch {
      // permissions.query not supported — fall through to getUserMedia
    }

    let captureNode: AudioWorkletNode;
    let playbackNode: AudioWorkletNode;

    try {
      const audio = await setupAudio();
      captureNode = audio.captureNode;
      playbackNode = audio.playbackNode;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (err instanceof DOMException && err.name === "NotAllowedError") {
        options.onError?.(
          "mic_denied",
          "Microphone permission denied. Click the lock/site-settings icon in your address bar, allow the microphone, then reload."
        );
      } else {
        options.onError?.("audio_error", `Audio setup failed: ${msg}`);
      }
      return;
    }

    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;

    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      setState((s) => ({ ...s, isConnected: true }));
    };

    ws.onclose = () => {
      setState((s) => ({
        ...s,
        isConnected: false,
        isActive: false,
        turnState: "idle",
        sessionId: null,
      }));
    };

    ws.onerror = () => {
      options.onError?.("ws_error", "WebSocket connection error");
    };

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        // Binary = bot audio chunk
        const float32 = pcm16ToFloat32(event.data);
        playbackNode.port.postMessage({ audio: Array.from(float32) });
        return;
      }

      // Text = JSON event
      try {
        const msg = JSON.parse(event.data) as ServerEvent;

        switch (msg.type) {
          case "session_created":
            setState((s) => ({
              ...s,
              sessionId: msg.session_id,
              isActive: true,
            }));
            break;

          case "transcript_partial":
            options.onTranscript?.(msg.text, false, msg.turn_id);
            break;

          case "transcript_final":
            options.onTranscript?.(msg.text, true, msg.turn_id);
            break;

          case "turn_state":
            setState((s) => ({ ...s, turnState: msg.state }));
            options.onTurnState?.(msg.state, msg.turn_id);

            // Clear playback buffer on state transitions away from bot_speaking
            if (msg.state !== "bot_speaking") {
              playbackNode.port.postMessage({ clear: true });
            }
            break;

          case "barge_in_ack":
            // Clear playback immediately on barge-in
            playbackNode.port.postMessage({ clear: true });
            break;

          case "error":
            options.onError?.(msg.code, msg.message);
            break;
        }
      } catch {
        // Ignore parse errors
      }
    };

    // Wire capture worklet to send audio via WebSocket
    captureNode.port.onmessage = (e) => {
      if (ws.readyState === WebSocket.OPEN && e.data.audio) {
        const pcm16 = float32ToPcm16(new Float32Array(e.data.audio));
        ws.send(pcm16);
      }
    };
  }, [setupAudio, options]);

  // --- Barge-in ---

  const bargeIn = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "barge_in" }));
      // Immediately clear local playback
      playbackNodeRef.current?.port.postMessage({ clear: true });
    }
  }, []);

  // --- Disconnect ---

  const disconnect = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.send(JSON.stringify({ type: "session_end" }));
      wsRef.current.close();
      wsRef.current = null;
    }

    // Stop mic
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;

    // Close audio contexts
    captureCtxRef.current?.close();
    captureCtxRef.current = null;
    playbackCtxRef.current?.close();
    playbackCtxRef.current = null;

    setState({
      isConnected: false,
      isActive: false,
      turnState: "idle",
      sessionId: null,
    });
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      disconnect();
    };
  }, [disconnect]);

  return {
    state,
    connect,
    disconnect,
    bargeIn,
  };
}
