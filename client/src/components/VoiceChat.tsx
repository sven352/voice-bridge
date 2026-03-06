"use client";

import { useCallback, useRef, useState } from "react";
import { useVoiceSession } from "@/hooks/useVoiceSession";
import { StatusIndicator } from "@/components/StatusIndicator";
import { TranscriptView, type TranscriptEntry } from "@/components/TranscriptView";
import { AudioVisualizer } from "@/components/AudioVisualizer";
import type { TurnState } from "@/lib/events";

export function VoiceChat() {
  const [entries, setEntries] = useState<TranscriptEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const currentTurnRef = useRef<{ turnId: number; role: "user" | "assistant" }>({
    turnId: 0,
    role: "user",
  });

  const handleTranscript = useCallback(
    (text: string, isFinal: boolean, turnId: number) => {
      setEntries((prev) => {
        // Find existing entry for this turn/role and update it
        const existing = prev.findIndex(
          (e) => e.turnId === turnId && e.role === "user" && !e.isFinal
        );

        if (existing >= 0) {
          const updated = [...prev];
          updated[existing] = { ...updated[existing], text, isFinal };
          return updated;
        }

        // New entry
        return [...prev, { role: "user", text, isFinal, turnId }];
      });
    },
    []
  );

  const handleTurnState = useCallback(
    (state: TurnState, turnId: number) => {
      currentTurnRef.current = {
        turnId,
        role: state === "bot_speaking" ? "assistant" : "user",
      };
    },
    []
  );

  const handleError = useCallback((code: string, message: string) => {
    setError(`${message}`);
    // Keep mic permission errors visible longer
    const timeout = code === "mic_denied" ? 15000 : 5000;
    setTimeout(() => setError(null), timeout);
  }, []);

  const { state, connect, disconnect, bargeIn } = useVoiceSession({
    onTranscript: handleTranscript,
    onTurnState: handleTurnState,
    onError: handleError,
  });

  return (
    <div className="flex flex-col gap-6">
      {/* Status bar */}
      <div className="flex items-center justify-between px-4">
        <StatusIndicator state={state.turnState} />
        {state.sessionId && (
          <span className="text-xs text-[var(--color-text-muted)]">
            Session: {state.sessionId.slice(0, 8)}...
          </span>
        )}
      </div>

      {/* Transcript area */}
      <div className="bg-[var(--color-surface)] rounded-2xl min-h-[300px] border border-white/5">
        <TranscriptView entries={entries} />
      </div>

      {/* Visualizer */}
      <AudioVisualizer state={state.turnState} />

      {/* Controls */}
      <div className="flex items-center justify-center gap-4">
        {!state.isActive ? (
          <button
            onClick={connect}
            className="px-8 py-3 rounded-full font-medium transition-all
                       bg-[var(--color-primary)] hover:brightness-110
                       active:scale-95 text-white shadow-lg"
            style={{
              boxShadow: "0 0 20px var(--color-primary-glow)",
            }}
          >
            Start Conversation
          </button>
        ) : (
          <>
            {/* Barge-in button — visible when bot is speaking */}
            {state.turnState === "bot_speaking" && (
              <button
                onClick={bargeIn}
                className="px-6 py-3 rounded-full font-medium transition-all
                           bg-[var(--color-warning)] hover:brightness-110
                           active:scale-95 text-black"
              >
                Interrupt
              </button>
            )}
            <button
              onClick={disconnect}
              className="px-6 py-3 rounded-full font-medium transition-all
                         bg-[var(--color-error)] hover:brightness-110
                         active:scale-95 text-white"
            >
              End
            </button>
          </>
        )}
      </div>

      {/* Error toast */}
      {error && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 max-w-md bg-[var(--color-error)] text-white px-4 py-3 rounded-lg text-sm shadow-lg text-center">
          {error}
        </div>
      )}
    </div>
  );
}
