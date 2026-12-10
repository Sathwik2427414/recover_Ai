"""
Application clock - SPEC.md section 13.
All code MUST call clock.now() instead of datetime.now() or datetime.utcnow().
The demo clock adds an offset to allow time-shifting in demo mode.
"""
from __future__ import annotations
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass


@dataclass
class DemoState:
    offset_hours: float = 0.0


_demo_state = DemoState()


def now() -> datetime:
    """Return the current UTC time, adjusted by the demo offset if set."""
    base = datetime.now(tz=timezone.utc)
    if _demo_state.offset_hours != 0.0:
        base = base + timedelta(hours=_demo_state.offset_hours)
    return base


def get_demo_state() -> DemoState:
    return _demo_state


def set_demo_offset(hours: float) -> None:
    """Advance the demo clock by the given number of hours."""
    _demo_state.offset_hours += hours


def reset_demo_clock() -> None:
    _demo_state.offset_hours = 0.0
