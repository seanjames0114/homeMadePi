"""Chat memory.

The Claude API is stateless, so the whole conversation is sent on every call. It is kept
here, in memory only, with tool calls and results so follow-up questions work.
"""
import threading
import time
from dataclasses import dataclass, field

MAX_TURNS = 10  # once a chat is longer than this...
KEEP_TURNS = 6  # ...only this many recent questions are kept
IDLE_SECS = 12 * 3600
MAX_CONVERSATIONS = 50


@dataclass
class Conversation:
    # The system prompt is fixed for the whole chat: changing it would invalidate
    # both the prompt cache and the signatures on Claude's thinking blocks.
    system: str
    messages: list = field(default_factory=list)
    notes: list = field(default_factory=list)  # what happened since the last reply
    last_used: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def remembered(self) -> int:
        """How many of the person's questions Claude can still see."""
        return len(_turn_starts(self.messages))


class ConversationStore:
    def __init__(self) -> None:
        self._conversations: dict[str, Conversation] = {}
        self._lock = threading.Lock()

    def get(self, chat_id: str, system: str) -> Conversation:
        """Return the conversation, starting it with `system` if it is new."""
        now = time.time()
        with self._lock:
            self._drop_idle(now)
            if chat_id not in self._conversations:
                while len(self._conversations) >= MAX_CONVERSATIONS:
                    oldest = min(self._conversations, key=lambda key: self._conversations[key].last_used)
                    del self._conversations[oldest]
                self._conversations[chat_id] = Conversation(system)
            conversation = self._conversations[chat_id]
            conversation.last_used = now
            return conversation

    def find(self, chat_id: str) -> Conversation | None:
        with self._lock:
            return self._conversations.get(chat_id)

    def clear(self, chat_id: str) -> None:
        with self._lock:
            self._conversations.pop(chat_id, None)

    def _drop_idle(self, now: float) -> None:
        idle = [key for key, chat in self._conversations.items() if now - chat.last_used > IDLE_SECS]
        for key in idle:
            del self._conversations[key]


def _turn_starts(messages: list) -> list[int]:
    """Indexes of the questions people typed (tool results are also "user" messages, but lists)."""
    return [i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], str)]


def trim(messages: list) -> list:
    """Drop the oldest questions, always whole, so a tool call never loses its result.

    Several go at once so the prompt cache isn't reset on every message. Thinking blocks are
    signed against everything before them, so the ones that remain are removed as well.
    """
    starts = _turn_starts(messages)
    if len(starts) <= MAX_TURNS:
        return messages
    kept = []
    for message in messages[starts[-KEEP_TURNS]:]:
        if message["role"] == "assistant" and not isinstance(message["content"], str):
            content = [b for b in message["content"] if b.type not in ("thinking", "redacted_thinking")]
            message = {"role": "assistant", "content": content or "(no reply)"}
        kept.append(message)
    return kept
