"use client";

import type { TurnState } from "@/lib/events";

interface AudioVisualizerProps {
  state: TurnState;
}

/**
 * Simple bar-based audio visualizer that animates based on turn state.
 */
export function AudioVisualizer({ state }: AudioVisualizerProps) {
  const isActive = state === "user_speaking" || state === "bot_speaking";
  const barCount = 5;

  const color =
    state === "user_speaking"
      ? "var(--color-success)"
      : state === "bot_speaking"
      ? "var(--color-primary)"
      : "var(--color-text-muted)";

  return (
    <div className="flex items-center justify-center gap-1 h-8">
      {Array.from({ length: barCount }).map((_, i) => (
        <div
          key={i}
          className="w-1 rounded-full transition-all duration-150"
          style={{
            backgroundColor: color,
            height: isActive ? undefined : "4px",
            animation: isActive
              ? `wave 0.8s ease-in-out ${i * 0.1}s infinite`
              : "none",
            minHeight: "4px",
            maxHeight: "24px",
          }}
        />
      ))}
    </div>
  );
}
