"use client";

import type { TurnState } from "@/lib/events";

const STATE_CONFIG: Record<
  TurnState,
  { label: string; color: string; animate: boolean }
> = {
  idle: { label: "Ready", color: "var(--color-text-muted)", animate: false },
  user_speaking: {
    label: "Listening...",
    color: "var(--color-success)",
    animate: true,
  },
  thinking: {
    label: "Thinking...",
    color: "var(--color-warning)",
    animate: true,
  },
  bot_speaking: {
    label: "Speaking...",
    color: "var(--color-primary)",
    animate: true,
  },
};

interface StatusIndicatorProps {
  state: TurnState;
}

export function StatusIndicator({ state }: StatusIndicatorProps) {
  const config = STATE_CONFIG[state];

  return (
    <div className="flex items-center gap-2">
      <div className="relative">
        <div
          className="w-3 h-3 rounded-full"
          style={{ backgroundColor: config.color }}
        />
        {config.animate && (
          <div
            className="absolute inset-0 w-3 h-3 rounded-full animate-pulse-ring"
            style={{ backgroundColor: config.color }}
          />
        )}
      </div>
      <span className="text-sm" style={{ color: config.color }}>
        {config.label}
      </span>
    </div>
  );
}
