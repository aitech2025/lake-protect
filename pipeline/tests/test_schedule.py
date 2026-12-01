"""D-080: the scheduled screener keeps its week across restarts."""
import datetime as dt

from lake_protect.cli import _schedule_wait

NOW = dt.datetime(2026, 12, 1, 6, tzinfo=dt.timezone.utc)


def test_a_restart_waits_out_the_week_since_the_last_screen():
    two_days_ago = (NOW - dt.timedelta(days=2)).isoformat()
    assert _schedule_wait(two_days_ago, 168, NOW) == 5 * 24 * 3600


def test_a_screen_is_due_when_the_week_is_over_or_there_was_none():
    assert _schedule_wait((NOW - dt.timedelta(days=8)).isoformat(), 168, NOW) == 0
    assert _schedule_wait(None, 168, NOW) == 0
    assert _schedule_wait("2026-11-30T06:00:00Z", 168, NOW) == 6 * 24 * 3600  # a Z suffix is read too
