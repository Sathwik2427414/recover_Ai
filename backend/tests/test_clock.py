"""Clock tests - ensures clock.now() works and demo offset works."""
from datetime import timezone
from app.core.clock import now, set_demo_offset, reset_demo_clock, get_demo_state


def test_now_returns_utc():
    t = now()
    assert t.tzinfo is not None


def test_demo_offset_advances_time():
    reset_demo_clock()
    t1 = now()
    set_demo_offset(24.0)
    t2 = now()
    diff = t2 - t1
    assert diff.total_seconds() >= 24 * 3600 - 1
    reset_demo_clock()


def test_demo_offset_reset():
    set_demo_offset(10.0)
    reset_demo_clock()
    assert get_demo_state().offset_hours == 0.0


def test_multiple_offsets_accumulate():
    reset_demo_clock()
    set_demo_offset(12.0)
    set_demo_offset(12.0)
    assert get_demo_state().offset_hours == 24.0
    reset_demo_clock()


def test_offset_is_additive_not_replacement():
    reset_demo_clock()
    set_demo_offset(5.0)
    set_demo_offset(3.0)
    assert get_demo_state().offset_hours == 8.0
    reset_demo_clock()
