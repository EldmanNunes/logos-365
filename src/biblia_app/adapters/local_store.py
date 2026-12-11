from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import TypedDict
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from biblia_app.domain.models import DailyPlanEntry, DayNumber, PassageSegment, PlanType


class _RawSegment(TypedDict):
    book_code: str
    start_chapter: int
    start_verse: int | None
    end_chapter: int
    end_verse: int | None


class _RawPlanDay(TypedDict):
    day: int
    raw_reference: str
    segments: list[_RawSegment]


class ReflectionEntry(BaseModel):
    raw_reference: str
    note_text: str
    updated_at: datetime


class FavoriteVerse(BaseModel):
    reference_label: str
    text: str
    saved_on: date


class LocalUserState(BaseModel):
    chosen_plan: PlanType = PlanType.CHRONOLOGICAL
    plan_start_date: date = Field(default_factory=date.today)
    timezone: str = "America/Sao_Paulo"
    completed_days: dict[str, dict[int, date]] = Field(default_factory=dict)
    reflections: dict[str, dict[int, ReflectionEntry]] = Field(default_factory=dict)
    favorites: list[FavoriteVerse] = Field(default_factory=list)

def today_in_timezone(tz_name: str) -> date:
    return datetime.now(ZoneInfo(tz_name)).date()


def load_plan_entries(plans_dir: Path, plan_type: PlanType) -> tuple[DailyPlanEntry, ...]:
    plan_path = plans_dir / f"{plan_type.value}.json"
    raw_items: list[_RawPlanDay] = json.loads(plan_path.read_text(encoding="utf-8"))
    entries: list[DailyPlanEntry] = []
    for item in raw_items:
        segments = tuple(
            PassageSegment(
                book_code=seg["book_code"],
                start_chapter=seg["start_chapter"],
                start_verse=seg["start_verse"],
                end_chapter=seg["end_chapter"],
                end_verse=seg["end_verse"],
            )
            for seg in item["segments"]
        )
        entries.append(
            DailyPlanEntry(
                day=item["day"],
                raw_reference=item["raw_reference"],
                segments=segments,
            )
        )
    return tuple(entries)


class LocalProgressStore:
    def __init__(self, state_path: Path) -> None:
        self._path = state_path

    def load(self) -> LocalUserState:
        if not self._path.exists():
            return LocalUserState()
        return LocalUserState.model_validate_json(self._path.read_text(encoding="utf-8"))

    def save(self, state: LocalUserState) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(state.model_dump_json(indent=2), encoding="utf-8")

    def mark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState:
        plan_key = state.chosen_plan.value
        plan_map = state.completed_days.setdefault(plan_key, {})
        plan_map[day] = today_in_timezone(state.timezone)
        self.save(state)
        return state

    def unmark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState:
        plan_key = state.chosen_plan.value
        state.completed_days.setdefault(plan_key, {}).pop(day, None)
        self.save(state)
        return state

    def save_reflection(
        self,
        state: LocalUserState,
        day: DayNumber,
        raw_reference: str,
        note_text: str,
    ) -> LocalUserState:
        plan_key = state.chosen_plan.value
        plan_notes = state.reflections.setdefault(plan_key, {})
        cleaned = note_text.strip()
        if cleaned:
            plan_notes[day] = ReflectionEntry(
                raw_reference=raw_reference,
                note_text=cleaned,
                updated_at=datetime.now(ZoneInfo(state.timezone)),
            )
        else:
            plan_notes.pop(day, None)
        self.save(state)
        return state

    def toggle_favorite(
        self, state: LocalUserState, reference_label: str, text: str
    ) -> LocalUserState:
        existing_idx = next(
            (i for i, fav in enumerate(state.favorites) if fav.reference_label == reference_label),
            None,
        )
        if existing_idx is not None:
            state.favorites.pop(existing_idx)
        else:
            state.favorites.insert(
                0,
                FavoriteVerse(
                    reference_label=reference_label,
                    text=text,
                    saved_on=today_in_timezone(state.timezone),
                ),
            )
        self.save(state)
        return state

    def reset_plan(
        self,
        state: LocalUserState,
        *,
        keep_reflections: bool = True,
    ) -> LocalUserState:
        plan_key = state.chosen_plan.value
        state.completed_days[plan_key] = {}
        state.plan_start_date = today_in_timezone(state.timezone)
        if not keep_reflections:
            state.reflections[plan_key] = {}
        self.save(state)
        return state
