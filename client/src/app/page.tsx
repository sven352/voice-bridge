import { VoiceChat } from "@/components/VoiceChat";

export default function Home() {
  return (
    <main className="min-h-screen flex flex-col items-center justify-center p-6">
      <div className="w-full max-w-2xl">
        <header className="text-center mb-8">
          <h1 className="text-3xl font-bold mb-2">Voice Bridge</h1>
          <p className="text-[var(--color-text-muted)]">
            Real-time voice conversation
          </p>
        </header>
        <VoiceChat />
      </div>
    </main>
  );
}
