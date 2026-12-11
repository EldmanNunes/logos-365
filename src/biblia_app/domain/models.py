from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

type DayNumber = int
type BookCode = str


class PlanType(StrEnum):
    CHRONOLOGICAL = "cronologico"
    SEQUENTIAL = "sequencial"


class NotificationChannel(StrEnum):
    EMAIL = "email"
    TELEGRAM = "telegram"


@dataclass(frozen=True, slots=True)
class PassageSegment:
    """Representa um trecho bíblico contínuo e normalizado."""

    book_code: BookCode
    start_chapter: int
    start_verse: int | None
    end_chapter: int
    end_verse: int | None

    def __post_init__(self) -> None:
        if self.start_chapter < 1 or self.end_chapter < self.start_chapter:
            raise ValueError(
                f"Intervalo de capítulos inválido: {self.start_chapter}-{self.end_chapter}"
            )
        if (
            self.start_chapter == self.end_chapter
            and self.start_verse is not None
            and self.end_verse is not None
            and self.end_verse < self.start_verse
        ):
            raise ValueError(
                f"Intervalo de versículos inválido: {self.start_verse}-{self.end_verse}"
            )

    @property
    def covered_chapters(self) -> tuple[int, ...]:
        return tuple(range(self.start_chapter, self.end_chapter + 1))


@dataclass(frozen=True, slots=True)
class DailyPlanEntry:
    day: DayNumber
    raw_reference: str
    segments: tuple[PassageSegment, ...]


@dataclass(frozen=True, slots=True)
class Verse:
    book_code: BookCode
    book_name: str
    chapter: int
    verse: int
    text: str


@dataclass(frozen=True, slots=True)
class StreakSnapshot:
    current_streak: int
    longest_streak: int
    last_reading_date: date | None
    total_days_completed: int
    unlocked_milestones: tuple[int, ...]
