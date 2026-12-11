from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import Field
from supabase import Client, create_client

from biblia_app.adapters.local_store import (
    FavoriteVerse,
    LocalUserState,
    ReflectionEntry,
    today_in_timezone,
)
from biblia_app.domain.models import DayNumber, PlanType


class CloudUserState(LocalUserState):
    email: str = ""
    notify_email: bool = True
    notify_telegram: bool = False
    telegram_chat_id: int | None = None
    notification_hour: int = Field(default=6, ge=0, le=23)


@dataclass(frozen=True, slots=True)
class AuthSession:
    user_id: str
    email: str
    access_token: str
    refresh_token: str


def create_anon_client(supabase_url: str, supabase_key: str) -> Client:
    return create_client(supabase_url, supabase_key)


def sign_in_with_password(
    supabase_url: str,
    supabase_key: str,
    email: str,
    password: str,
) -> AuthSession:
    client = create_anon_client(supabase_url, supabase_key)
    res = client.auth.sign_in_with_password({"email": email, "password": password})
    if res.session is None or res.user is None:
        raise ValueError("Não foi possível iniciar sessão. Verifique seu e-mail e senha.")
    return AuthSession(
        user_id=str(res.user.id),
        email=str(res.user.email or email),
        access_token=res.session.access_token,
        refresh_token=res.session.refresh_token,
    )


def sign_up_with_password(
    supabase_url: str,
    supabase_key: str,
    email: str,
    password: str,
) -> AuthSession | None:
    """Retorna AuthSession se login imediato, ou None se exigir confirmação de e-mail."""
    client = create_anon_client(supabase_url, supabase_key)
    res = client.auth.sign_up({"email": email, "password": password})
    if res.user is None:
        raise ValueError("Não foi possível criar a conta.")
    if res.session is None:
        return None
    return AuthSession(
        user_id=str(res.user.id),
        email=str(res.user.email or email),
        access_token=res.session.access_token,
        refresh_token=res.session.refresh_token,
    )


def _as_dict_list(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


class SupabaseProgressStore:
    """Persistência por sessão autenticada respeitando Row Level Security (RLS)."""

    def __init__(self, supabase_url: str, supabase_key: str, session: AuthSession) -> None:
        self._client = create_anon_client(supabase_url, supabase_key)
        self._client.postgrest.auth(session.access_token)
        self._user_id = session.user_id
        self._email = session.email

    def load(self) -> CloudUserState:
        prof_res = (
            self._client.table("profiles")
            .select("*")
            .eq("id", self._user_id)
            .limit(1)
            .execute()
        )
        prof_rows = _as_dict_list(prof_res.data)
        if not prof_rows:
            self._client.table("profiles").upsert(
                {"id": self._user_id, "email": self._email},
                on_conflict="id",
            ).execute()
            profile: dict[str, Any] = {}
        else:
            profile = prof_rows[0]

        prog_res = (
            self._client.table("user_progress")
            .select("plan_type, day_number, read_on_local_date")
            .eq("user_id", self._user_id)
            .execute()
        )
        completed_days: dict[str, dict[int, date]] = {
            PlanType.CHRONOLOGICAL.value: {},
            PlanType.SEQUENTIAL.value: {},
        }
        for row in _as_dict_list(prog_res.data):
            p_type = str(row["plan_type"])
            day_num = int(row["day_number"])
            read_date = date.fromisoformat(str(row["read_on_local_date"]))
            completed_days.setdefault(p_type, {})[day_num] = read_date

        refl_res = (
            self._client.table("reflections")
            .select("plan_type, day_number, raw_reference, note_text, updated_at")
            .eq("user_id", self._user_id)
            .execute()
        )
        reflections: dict[str, dict[int, ReflectionEntry]] = {
            PlanType.CHRONOLOGICAL.value: {},
            PlanType.SEQUENTIAL.value: {},
        }
        for row in _as_dict_list(refl_res.data):
            p_type = str(row["plan_type"])
            day_num = int(row["day_number"])
            reflections.setdefault(p_type, {})[day_num] = ReflectionEntry(
                raw_reference=str(row["raw_reference"]),
                note_text=str(row["note_text"]),
                updated_at=datetime.fromisoformat(str(row["updated_at"])),
            )

        fav_res = (
            self._client.table("favorites")
            .select("reference_label, verse_text, saved_on")
            .eq("user_id", self._user_id)
            .order("created_at", desc=True)
            .execute()
        )
        favorites = [
            FavoriteVerse(
                reference_label=str(row["reference_label"]),
                text=str(row["verse_text"]),
                saved_on=date.fromisoformat(str(row["saved_on"])),
            )
            for row in _as_dict_list(fav_res.data)
        ]

        tz = str(profile.get("timezone") or "America/Sao_Paulo")
        raw_start = profile.get("plan_start_date")
        start_date = (
            date.fromisoformat(str(raw_start)) if raw_start else today_in_timezone(tz)
        )
        raw_tg = profile.get("telegram_chat_id")

        return CloudUserState(
            email=str(profile.get("email") or self._email),
            chosen_plan=PlanType(str(profile.get("chosen_plan") or PlanType.CHRONOLOGICAL.value)),
            plan_start_date=start_date,
            timezone=tz,
            notify_email=bool(profile.get("notify_email", True)),
            notify_telegram=bool(profile.get("notify_telegram", False)),
            telegram_chat_id=int(raw_tg) if raw_tg is not None else None,
            notification_hour=int(profile.get("notification_hour", 6)),
            completed_days=completed_days,
            reflections=reflections,
            favorites=favorites,
        )

    def save(self, state: LocalUserState) -> None:
        payload: dict[str, Any] = {
            "id": self._user_id,
            "email": state.email if isinstance(state, CloudUserState) else self._email,
            "chosen_plan": state.chosen_plan.value,
            "plan_start_date": state.plan_start_date.isoformat(),
            "timezone": state.timezone,
        }
        if isinstance(state, CloudUserState):
            payload["notify_email"] = state.notify_email
            payload["notify_telegram"] = state.notify_telegram
            payload["telegram_chat_id"] = state.telegram_chat_id
            payload["notification_hour"] = state.notification_hour

        self._client.table("profiles").upsert(payload, on_conflict="id").execute()

    def mark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState:
        local_date = today_in_timezone(state.timezone)
        plan_key = state.chosen_plan.value
        self._client.table("user_progress").upsert(
            {
                "user_id": self._user_id,
                "plan_type": plan_key,
                "day_number": day,
                "read_on_local_date": local_date.isoformat(),
            },
            on_conflict="user_id,plan_type,day_number",
        ).execute()
        state.completed_days.setdefault(plan_key, {})[day] = local_date
        return state

    def unmark_day(self, state: LocalUserState, day: DayNumber) -> LocalUserState:
        plan_key = state.chosen_plan.value
        (
            self._client.table("user_progress")
            .delete()
            .eq("user_id", self._user_id)
            .eq("plan_type", plan_key)
            .eq("day_number", day)
            .execute()
        )
        state.completed_days.setdefault(plan_key, {}).pop(day, None)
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
            self._client.table("reflections").upsert(
                {
                    "user_id": self._user_id,
                    "plan_type": plan_key,
                    "day_number": day,
                    "raw_reference": raw_reference,
                    "note_text": cleaned,
                },
                on_conflict="user_id,plan_type,day_number",
            ).execute()
            plan_notes[day] = ReflectionEntry(
                raw_reference=raw_reference,
                note_text=cleaned,
                updated_at=datetime.now(ZoneInfo(state.timezone)),
            )
        else:
            (
                self._client.table("reflections")
                .delete()
                .eq("user_id", self._user_id)
                .eq("plan_type", plan_key)
                .eq("day_number", day)
                .execute()
            )
            plan_notes.pop(day, None)
        return state

    def toggle_favorite(
        self, state: LocalUserState, reference_label: str, text: str
    ) -> LocalUserState:
        existing_idx = next(
            (i for i, fav in enumerate(state.favorites) if fav.reference_label == reference_label),
            None,
        )
        if existing_idx is not None:
            (
                self._client.table("favorites")
                .delete()
                .eq("user_id", self._user_id)
                .eq("reference_label", reference_label)
                .execute()
            )
            state.favorites.pop(existing_idx)
        else:
            saved_on = today_in_timezone(state.timezone)
            self._client.table("favorites").upsert(
                {
                    "user_id": self._user_id,
                    "reference_label": reference_label,
                    "verse_text": text,
                    "saved_on": saved_on.isoformat(),
                },
                on_conflict="user_id,reference_label",
            ).execute()
            state.favorites.insert(
                0,
                FavoriteVerse(
                    reference_label=reference_label,
                    text=text,
                    saved_on=saved_on,
                ),
            )
        return state

    def reset_plan(
        self,
        state: LocalUserState,
        *,
        keep_reflections: bool = True,
    ) -> LocalUserState:
        plan_key = state.chosen_plan.value
        (
            self._client.table("user_progress")
            .delete()
            .eq("user_id", self._user_id)
            .eq("plan_type", plan_key)
            .execute()
        )
        state.completed_days[plan_key] = {}

        if not keep_reflections:
            (
                self._client.table("reflections")
                .delete()
                .eq("user_id", self._user_id)
                .eq("plan_type", plan_key)
                .execute()
            )
            state.reflections[plan_key] = {}

        state.plan_start_date = today_in_timezone(state.timezone)
        self.save(state)
        return state
