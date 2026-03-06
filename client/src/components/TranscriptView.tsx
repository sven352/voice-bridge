"use client";

interface TranscriptEntry {
  role: "user" | "assistant";
  text: string;
  isFinal: boolean;
  turnId: number;
}

interface TranscriptViewProps {
  entries: TranscriptEntry[];
}

export type { TranscriptEntry };

export function TranscriptView({ entries }: TranscriptViewProps) {
  if (entries.length === 0) {
    return (
      <div className="text-center py-12 text-[var(--color-text-muted)]">
        <p>Start speaking to begin the conversation</p>
      </div>
    );
  }

  return (
    <div className="space-y-3 max-h-96 overflow-y-auto p-4">
      {entries.map((entry, i) => (
        <div
          key={`${entry.turnId}-${entry.role}-${i}`}
          className={`flex ${
            entry.role === "user" ? "justify-end" : "justify-start"
          }`}
        >
          <div
            className={`max-w-[80%] rounded-2xl px-4 py-2 ${
              entry.role === "user"
                ? "bg-[var(--color-primary)] text-white"
                : "bg-[var(--color-surface)] text-[var(--color-text)]"
            } ${!entry.isFinal ? "opacity-70" : ""}`}
          >
            <p className="text-sm leading-relaxed">
              {entry.text}
              {!entry.isFinal && (
                <span className="inline-block ml-1 animate-pulse">▊</span>
              )}
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}
