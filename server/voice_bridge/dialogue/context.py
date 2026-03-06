"""Short-term context management for dialogue sessions (R-CTX-01).

Maintains a sliding window of conversation history plus summarization
for longer context. Long-term memory (R-CTX-02) is a future enhancement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Maximum number of message pairs to keep in full detail
MAX_DETAILED_TURNS = 10
# Total max messages including system prompt
MAX_MESSAGES = MAX_DETAILED_TURNS * 2 + 1


@dataclass
class DialogueContext:
    """Manages conversation context for a single session."""

    messages: list[dict[str, str]] = field(default_factory=list)
    summary: str = ""
    turn_count: int = 0

    def __post_init__(self) -> None:
        if not self.messages:
            self.messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a helpful voice assistant. Be concise and conversational. "
                        "Respond naturally as if having a real-time spoken conversation. "
                        "Keep responses brief — typically 1-3 sentences unless the user "
                        "asks for more detail."
                    ),
                }
            ]

    def add_user_message(self, text: str) -> None:
        """Add a user utterance to context."""
        self.messages.append({"role": "user", "content": text})
        self.turn_count += 1
        self._trim()

    def add_assistant_message(self, text: str) -> None:
        """Add an assistant response to context."""
        self.messages.append({"role": "assistant", "content": text})
        self._trim()

    def get_messages(self) -> list[dict[str, str]]:
        """Get the messages list for LLM input."""
        if self.summary:
            # Inject summary as context
            return [
                self.messages[0],  # system prompt
                {"role": "system", "content": f"Previous conversation summary: {self.summary}"},
                *self.messages[1:],
            ]
        return self.messages.copy()

    def _trim(self) -> None:
        """Trim context to stay within bounds while preserving system prompt."""
        if len(self.messages) <= MAX_MESSAGES:
            return

        system = self.messages[0]
        # Keep the most recent messages
        recent = self.messages[-(MAX_MESSAGES - 1) :]

        # Summarize trimmed messages (simplified — no LLM call for MVP)
        trimmed = self.messages[1 : -(MAX_MESSAGES - 1)]
        if trimmed:
            user_msgs = [m["content"] for m in trimmed if m["role"] == "user"]
            if user_msgs:
                self.summary = f"Earlier topics discussed: {'; '.join(user_msgs[:5])}"

        self.messages = [system] + recent
        logger.debug("Context trimmed to %d messages (summary: %s)", len(self.messages), bool(self.summary))

    def clear(self) -> None:
        """Reset context."""
        self.__post_init__()
        self.summary = ""
        self.turn_count = 0
