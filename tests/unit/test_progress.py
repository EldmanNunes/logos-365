from __future__ import annotations

from datetime import date, timedelta

from hypothesis import given
from hypothesis import strategies as st

from biblia_app.domain.models import DailyPlanEntry, PassageSegment, Verse
from biblia_app.domain.progress import (
    calculate_streak,
    compute_book_completion,
    compute_expected_day,
    compute_recalibrated_start_date,
    estimate_reading_minutes,
    find_pending_days,
)


def test_streak_active_when_read_yesterday() -> None:
    today = date(2026, 12, 11)
    dates = [date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10)]
    snap = calculate_streak(dates, today_local=today, total_days_completed=3)

    assert snap.current_streak == 3
    assert snap.longest_streak == 3
    assert snap.last_reading_date == date(2026, 12, 10)
    assert snap.unlocked_milestones == ()


def test_streak_resets_when_missed_two_days_but_keeps_record() -> None:
    today = date(2026, 12, 11)
    dates = [today - timedelta(days=d) for d in range(10, 2, -1)]
    snap = calculate_streak(dates, today_local=today, total_days_completed=8)

    assert snap.current_streak == 0
    assert snap.longest_streak == 8
    assert snap.unlocked_milestones == (7,)


@given(offsets=st.lists(st.integers(min_value=-400, max_value=0), max_size=365))
def test_streak_invariants(offsets: list[int]) -> None:
    today = date(2026, 12, 11)
    dates = [today + timedelta(days=offset) for offset in offsets]
    snap = calculate_streak(dates, today_local=today, total_days_completed=len(set(dates)))

    assert 0 <= snap.current_streak <= snap.longest_streak
    assert snap.longest_streak <= len(set(dates))
    if not dates:
        assert snap.current_streak == 0


def test_book_completion_never_exceeds_one_with_overlapping_days() -> None:
    entries = [
        DailyPlanEntry(51, "Números 11-12:16", (PassageSegment("NUM", 11, 1, 12, 16),)),
        DailyPlanEntry(52, "Números 12-14", (PassageSegment("NUM", 12, None, 14, None),)),
    ]
    progress = compute_book_completion(entries, completed_days={51, 52})
    assert progress["NUM"] == 1.0


def test_estimate_minutes_and_recalibration() -> None:
    verses = [Verse("GEN", "Gênesis", 1, 1, "palavra " * 360)]
    assert estimate_reading_minutes(verses) == 2

    today = date(2026, 12, 11)
    start = date(2026, 12, 1)
    assert compute_expected_day(start, today) == 11
    assert find_pending_days(5, {1, 2, 4}) == [3, 5]

    new_start = compute_recalibrated_start_date(next_unread_day=3, today_local=today)
    assert compute_expected_day(new_start, today) == 3
