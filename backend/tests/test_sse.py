"""
P2 tests: SSE EventBus — publish/subscribe, ring buffer, heartbeat, done signal.
SPEC.md sections 8.3, 15.5
"""
from __future__ import annotations

import asyncio

import pytest

from app.core.sse import EventBus, format_sse


@pytest.fixture
def bus():
    return EventBus()


# ---------------------------------------------------------------------------
# Basic pub/sub
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_publish_delivers_to_subscriber(bus):
    conv_id = "conv-1"
    received = []

    async def _consume():
        async for event in bus.subscribe(conv_id, timeout=1.0):
            received.append(event)
            if event.get("type") == "done":
                break

    task = asyncio.create_task(_consume())
    await asyncio.sleep(0.05)
    await bus.publish(conv_id, {"type": "token", "delta": "hello "})
    await bus.publish(conv_id, {"type": "done"})
    await asyncio.wait_for(task, timeout=2.0)

    assert any(e.get("type") == "token" for e in received)
    assert any(e.get("type") == "done" for e in received)


@pytest.mark.asyncio
async def test_publish_to_different_conv_not_received(bus):
    received = []

    async def _consume():
        async for event in bus.subscribe("conv-A", timeout=0.3):
            received.append(event)
            if event.get("type") == "done":
                break

    task = asyncio.create_task(_consume())
    await asyncio.sleep(0.05)
    await bus.publish("conv-B", {"type": "token", "delta": "noise"})
    await asyncio.wait_for(task, timeout=1.0)

    # Only the timeout ping should arrive (no done from conv-B)
    assert not any(e.get("delta") == "noise" for e in received)


@pytest.mark.asyncio
async def test_multiple_subscribers_all_receive(bus):
    conv_id = "conv-multi"
    results: list[list] = [[], []]

    async def _consume(idx: int):
        async for event in bus.subscribe(conv_id, timeout=1.0):
            results[idx].append(event)
            if event.get("type") == "done":
                break

    t1 = asyncio.create_task(_consume(0))
    t2 = asyncio.create_task(_consume(1))
    await asyncio.sleep(0.05)
    await bus.publish(conv_id, {"type": "token", "delta": "hi"})
    await bus.publish(conv_id, {"type": "done"})
    await asyncio.gather(t1, t2)

    for r in results:
        assert any(e.get("type") == "token" for e in r)


@pytest.mark.asyncio
async def test_subscriber_cleaned_up_after_exit(bus):
    conv_id = "conv-cleanup"

    async def _consume():
        async for event in bus.subscribe(conv_id, timeout=0.1):
            if event.get("type") == "done":
                break

    task = asyncio.create_task(_consume())
    await asyncio.wait_for(task, timeout=2.0)
    # Give the context manager cleanup a tick to run
    await asyncio.sleep(0)
    assert conv_id not in bus._subscribers


# ---------------------------------------------------------------------------
# format_sse
# ---------------------------------------------------------------------------

def test_format_sse_has_data_prefix():
    line = format_sse({"type": "token", "delta": "hi"})
    assert line.startswith("data: ")
    assert line.endswith("\n\n")


def test_format_sse_valid_json():
    import json
    line = format_sse({"type": "done"})
    payload = line.removeprefix("data: ").strip()
    parsed = json.loads(payload)
    assert parsed["type"] == "done"
