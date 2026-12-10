"""
Server-Sent Events (SSE) support - SPEC.md sections 8.3, 15.5.

EventBus: in-memory pub/sub keyed by conversation_id.
           Each subscriber gets its own asyncio.Queue (ring-buffered to 100 events).
           A background heartbeat task keeps connections alive.

Usage:
    # Publisher (from graph runner):
    await event_bus.publish(conversation_id, {"type": "token", "delta": "..."})

    # Subscriber (SSE endpoint):
    async for event in event_bus.subscribe(conversation_id):
        yield f"data: {json.dumps(event)}\n\n"
"""
from __future__ import annotations

import asyncio
import json
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import AsyncGenerator

RING_BUFFER_SIZE = 100
HEARTBEAT_INTERVAL = 15  # seconds


class EventBus:
    """In-process pub/sub for SSE streams."""

    def __init__(self) -> None:
        # conversation_id -> set of queues (one per active subscriber)
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        # Buffer events published shortly before a subscriber connects (avoids POST/GET race)
        self._pending: dict[str, list[dict]] = defaultdict(list)

    async def publish(self, conversation_id: str, event: dict) -> None:
        """Push an event to all subscribers for this conversation."""
        subs = list(self._subscribers.get(conversation_id, []))
        if not subs:
            buf = self._pending[conversation_id]
            if len(buf) >= RING_BUFFER_SIZE:
                buf.pop(0)
            buf.append(event)
            # Prevent unbounded growth across abandoned conversation IDs
            if len(self._pending) > 200:
                oldest_key = next(iter(self._pending))
                if oldest_key != conversation_id:
                    del self._pending[oldest_key]
            return

        for q in subs:
            # Drop oldest if at capacity (ring-buffer behaviour)
            if q.qsize() >= RING_BUFFER_SIZE:
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            await q.put(event)

    @asynccontextmanager
    async def _subscriber_ctx(self, conversation_id: str):
        q: asyncio.Queue = asyncio.Queue(maxsize=RING_BUFFER_SIZE)
        self._subscribers[conversation_id].add(q)
        try:
            yield q
        finally:
            self._subscribers[conversation_id].discard(q)
            if not self._subscribers[conversation_id]:
                del self._subscribers[conversation_id]

    async def subscribe(
        self, conversation_id: str, timeout: float = 300.0
    ) -> AsyncGenerator[dict, None]:
        """
        Async generator that yields events for a conversation.
        Sends a heartbeat ping every HEARTBEAT_INTERVAL seconds.
        Stops after `timeout` seconds of total connection time.
        """
        async with self._subscriber_ctx(conversation_id) as q:
            # Flush any buffered events emitted right before subscribe connected
            pending = self._pending.pop(conversation_id, [])
            for event in pending:
                yield event
                if event.get("type") == "done":
                    return

            deadline = asyncio.get_event_loop().time() + timeout
            while True:
                remaining = deadline - asyncio.get_event_loop().time()
                if remaining <= 0:
                    yield {"type": "done", "reason": "timeout"}
                    return
                try:
                    event = await asyncio.wait_for(
                        q.get(), timeout=min(HEARTBEAT_INTERVAL, remaining)
                    )
                    yield event
                    if event.get("type") == "done":
                        return
                except asyncio.TimeoutError:
                    # Send heartbeat keep-alive
                    yield {"type": "ping"}


def format_sse(event: dict) -> str:
    """Format a dict as an SSE data line."""
    return f"data: {json.dumps(event)}\n\n"


# Singleton — shared across the whole process
event_bus = EventBus()
