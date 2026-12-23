"""One in-memory collector per Telegram bot, owned by its event loop."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

from aiogram.types import Message

ChatKey = tuple[int, int, int]


def chat_key(message: Message, actor: int) -> ChatKey:
    return actor, message.chat.id, message.message_thread_id or 0


@dataclass
class _Batch:
    context: tuple[object, ...]
    result: asyncio.Future[str | None]
    parts: dict[str, int] = field(default_factory=dict)
    timer: asyncio.TimerHandle | None = None


class TextBatches:
    def __init__(self, delay: float, limit: int) -> None:
        self.delay = delay
        self.limit = limit
        self._pending: dict[ChatKey, _Batch] = {}

    def pending(self, key: ChatKey) -> bool:
        return key in self._pending

    def cancel(self, key: ChatKey, *, topic: int | None = None) -> bool:
        batch = self._pending.get(key)
        if batch is None or (topic is not None and batch.context[0] != topic):
            return False
        del self._pending[key]
        if batch.timer:
            batch.timer.cancel()
        if not batch.result.done():
            batch.result.set_result(None)
        return True

    def _finish(self, key: ChatKey, batch: _Batch) -> None:
        # Detach before waking the owner. A stale timer cannot claim a later batch.
        if self._pending.get(key) is not batch:
            return
        del self._pending[key]
        if not batch.result.done():
            ordered = sorted(batch.parts, key=batch.parts.__getitem__)
            batch.result.set_result("\n\n".join(ordered))

    def add(
        self, key: ChatKey, context: tuple[object, ...], message_id: int, text: str,
    ) -> asyncio.Future[str | None] | None:
        """Only the first handler waits and submits. All mutations are synchronous."""
        loop = asyncio.get_running_loop()
        batch = self._pending.get(key)
        if batch and (batch.context != context or batch.result.done()):
            self.cancel(key)
            batch = None
        owner = batch is None
        if batch is None:
            batch = self._pending[key] = _Batch(context, loop.create_future())
        if text in batch.parts:
            batch.parts[text] = min(batch.parts[text], message_id)
            return None
        batch.parts[text] = message_id
        if batch.timer:
            batch.timer.cancel()
        if len(batch.parts) >= self.limit:
            self._finish(key, batch)
        else:
            batch.timer = loop.call_later(self.delay, self._finish, key, batch)
        return batch.result if owner else None


# The Hub validates characters and the UTF-8 JSON string separately.
MAX_PROMPT_CHARS = 50_000
MAX_PROMPT_JSON_BYTES = 65_536


def prompt_too_large(text: str) -> bool:
    return (len(text) > MAX_PROMPT_CHARS
            or len(json.dumps(text, ensure_ascii=False).encode("utf-8")) > MAX_PROMPT_JSON_BYTES)
