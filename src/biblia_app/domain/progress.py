from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from biblia_app.domain.models import (
    BookCode,
    DailyPlanEntry,
    DayNumber,
    StreakSnapshot,
    Verse,
)

STREAK_MILESTONES: tuple[int, ...] = (7, 30, 100, 365)


def calculate_streak(
    reading_dates: Iterable[date],
    today_local: date,
    total_days_completed: int,
) -> StreakSnapshot:
    """Calcula a ofensiva atual e o recorde histórico a partir das datas locais de leitura."""
    ordered = sorted(set(reading_dates))
    if not ordered:
        return StreakSnapshot(0, 0, None, total_days_completed, ())

    longest = 1
    run = 1
    for prev, curr in zip(ordered, ordered[1:], strict=False):
        if curr - prev == timedelta(days=1):
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    last_date = ordered[-1]
    if last_date in (today_local, today_local - timedelta(days=1)):
        current = 1
        for idx in range(len(ordered) - 1, 0, -1):
            if ordered[idx] - ordered[idx - 1] == timedelta(days=1):
                current += 1
            else:
                break
    else:
        current = 0

    unlocked = tuple(m for m in STREAK_MILESTONES if longest >= m)
    return StreakSnapshot(
        current_streak=current,
        longest_streak=longest,
        last_reading_date=last_date,
        total_days_completed=total_days_completed,
        unlocked_milestones=unlocked,
    )


def compute_book_completion(
    plan_entries: Iterable[DailyPlanEntry],
    completed_days: set[DayNumber],
) -> dict[BookCode, float]:
    """
    Calcula o percentual concluído (0.0 a 1.0) de cada livro no plano ativo,
    deduplicando trechos para evitar >100% em livros com sobreposição.
    """
    total_units: dict[BookCode, set[tuple[int, int | None, int | None]]] = {}
    read_units: dict[BookCode, set[tuple[int, int | None, int | None]]] = {}

    for entry in plan_entries:
        is_done = entry.day in completed_days
        for seg in entry.segments:
            total_set = total_units.setdefault(seg.book_code, set())
            read_set = read_units.setdefault(seg.book_code, set())
            for chap in seg.covered_chapters:
                unit = (
                    chap,
                    seg.start_verse if chap == seg.start_chapter else None,
                    seg.end_verse if chap == seg.end_chapter else None,
                )
                total_set.add(unit)
                if is_done:
                    read_set.add(unit)

    return {
        book: (len(read_units[book]) / len(units) if units else 0.0)
        for book, units in total_units.items()
    }


def estimate_reading_minutes(verses: Iterable[Verse], words_per_minute: int = 180) -> int:
    """Estima o tempo de leitura da passagem em minutos (mínimo 1 minuto)."""
    total_words = sum(len(v.text.split()) for v in verses)
    if total_words == 0:
        return 1
    return max(1, round(total_words / words_per_minute))


def compute_expected_day(plan_start_date: date, today_local: date) -> DayNumber:
    """Retorna o dia esperado (1 a 365) com base na data de início do plano."""
    delta = (today_local - plan_start_date).days + 1
    return max(1, min(365, delta))


def find_pending_days(expected_day: DayNumber, completed_days: set[DayNumber]) -> list[DayNumber]:
    """Lista os dias de 1 até expected_day que ainda não foram concluídos."""
    return [day for day in range(1, expected_day + 1) if day not in completed_days]


def compute_recalibrated_start_date(next_unread_day: DayNumber, today_local: date) -> date:
    """Recalcula a data de início para que a próxima leitura pendente vire o 'Hoje'."""
    clamped_day = max(1, min(365, next_unread_day))
    return today_local - timedelta(days=clamped_day - 1)

@dataclass(frozen=True, slots=True)
class BibleDivision:
    testament: str
    title: str
    book_codes: tuple[BookCode, ...]


BIBLE_DIVISIONS: tuple[BibleDivision, ...] = (
    BibleDivision("AT", "Pentateuco", ("GEN", "EXO", "LEV", "NUM", "DEU")),
    BibleDivision(
        "AT",
        "Livros Históricos",
        ("JOS", "JDG", "RUT", "1SA", "2SA", "1KI", "2KI", "1CH", "2CH", "EZR", "NEH", "EST"),
    ),
    BibleDivision("AT", "Livros Poéticos e Sapienciais", ("JOB", "PSA", "PRO", "ECC", "SNG")),
    BibleDivision("AT", "Profetas Maiores", ("ISA", "JER", "LAM", "EZK", "DAN")),
    BibleDivision(
        "AT",
        "Profetas Menores",
        ("HOS", "JOL", "AMO", "OBA", "JON", "MIC", "NAM", "HAB", "ZEP", "HAG", "ZEC", "MAL"),
    ),
    BibleDivision("NT", "Evangelhos", ("MAT", "MRK", "LUK", "JHN")),
    BibleDivision("NT", "Livro Histórico", ("ACT",)),
    BibleDivision(
        "NT",
        "Epístolas Paulinas",
        (
            "ROM", "1CO", "2CO", "GAL", "EPH", "PHP", "COL",
            "1TH", "2TH", "1TI", "2TI", "TIT", "PHM",
        ),
    ),
    BibleDivision(
        "NT",
        "Epístolas Gerais",
        ("HEB", "JAS", "1PE", "2PE", "1JN", "2JN", "3JN", "JUD"),
    ),
    BibleDivision("NT", "Livro Profético", ("REV",)),
)
