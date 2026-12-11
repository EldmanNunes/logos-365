from __future__ import annotations

import logging
import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from supabase import Client, create_client

from biblia_app.adapters.bible_sqlite import SQLiteBibleRepository
from biblia_app.adapters.local_store import load_plan_entries
from biblia_app.adapters.notifier import (
    MailerConfig,
    NotificationPayload,
    send_email_reminder,
    send_telegram_reminder,
)
from biblia_app.domain.models import (
    DailyPlanEntry,
    DayNumber,
    NotificationChannel,
    PlanType,
)
from biblia_app.domain.progress import compute_expected_day, estimate_reading_minutes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("logos365.notifier")

REPO_ROOT = Path(__file__).resolve().parent.parent
PLANS_DIR = REPO_ROOT / "assets" / "plans"
BIBLE_DB_PATH = REPO_ROOT / "assets" / "bible_blivre.db"
DEFAULT_APP_URL = "https://logos-365.streamlit.app"
DEFAULT_TIMEZONE = "America/Sao_Paulo"


def _load_mailer_config() -> MailerConfig | None:
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_password = os.environ.get("SMTP_PASSWORD", "").strip()
    if not smtp_user or not smtp_password:
        return None
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    raw_port = os.environ.get("SMTP_PORT", "465").strip() or "465"
    return MailerConfig(
        smtp_host=smtp_host,
        smtp_port=int(raw_port),
        username=smtp_user,
        password=smtp_password,
    )


def _safe_timezone(tz_name: object) -> ZoneInfo:
    if isinstance(tz_name, str) and tz_name.strip():
        try:
            return ZoneInfo(tz_name.strip())
        except ZoneInfoNotFoundError:
            logger.warning("Fuso horário inválido (%s); usando padrão.", tz_name)
    return ZoneInfo(DEFAULT_TIMEZONE)


def _fetch_recent_sent_keys(
    client: Client,
    since_date: date,
) -> set[tuple[str, str, str]]:
    response = (
        client.table("notification_logs")
        .select("user_id,channel,target_local_date")
        .gte("target_local_date", since_date.isoformat())
        .execute()
    )
    sent_keys: set[tuple[str, str, str]] = set()
    for row in response.data:
        if not isinstance(row, dict):
            continue
        user_id = row.get("user_id")
        channel = row.get("channel")
        target_date = row.get("target_local_date")
        if (
            isinstance(user_id, str)
            and isinstance(channel, str)
            and isinstance(target_date, str)
        ):
            sent_keys.add((user_id, channel, target_date))
    return sent_keys


def _record_sent(
    client: Client,
    *,
    user_id: str,
    channel: NotificationChannel,
    target_local_date: date,
    day_number: DayNumber,
) -> None:
    (
        client.table("notification_logs")
        .upsert(
            {
                "user_id": user_id,
                "channel": channel.value,
                "target_local_date": target_local_date.isoformat(),
                "day_number": int(day_number),
            },
            on_conflict="user_id,channel,target_local_date",
        )
        .execute()
    )


def _build_payload(
    *,
    plan_type: PlanType,
    expected_day: DayNumber,
    app_url: str,
    plans_by_type: dict[PlanType, dict[int, DailyPlanEntry]],
    bible_repo: SQLiteBibleRepository,
    cache: dict[tuple[PlanType, DayNumber], NotificationPayload],
) -> NotificationPayload:
    cache_key = (plan_type, expected_day)
    if cache_key in cache:
        return cache[cache_key]

    entry = plans_by_type[plan_type][int(expected_day)]
    verses = bible_repo.get_entry_verses(entry)
    estimated_minutes = estimate_reading_minutes(verses)
    if verses:
        first = verses[0]
        opening_ref = f"{first.book_name} {first.chapter}:{first.verse}"
        opening_text = first.text
    else:
        opening_ref = entry.raw_reference
        opening_text = entry.raw_reference

    payload = NotificationPayload(
        day_number=expected_day,
        plan_type=plan_type,
        raw_reference=entry.raw_reference,
        estimated_minutes=estimated_minutes,
        opening_verse_ref=opening_ref,
        opening_verse_text=opening_text,
        app_url=app_url,
    )
    cache[cache_key] = payload
    return payload


def _parse_chat_id(raw_value: object) -> int | None:
    if isinstance(raw_value, int) and not isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, str) and raw_value.strip().lstrip("-").isdigit():
        return int(raw_value.strip())
    return None


def _process_profile(
    row: dict[str, Any],
    *,
    client: Client,
    mailer_config: MailerConfig | None,
    telegram_token: str,
    app_url: str,
    plans_by_type: dict[PlanType, dict[int, DailyPlanEntry]],
    bible_repo: SQLiteBibleRepository,
    payload_cache: dict[tuple[PlanType, DayNumber], NotificationPayload],
    sent_keys: set[tuple[str, str, str]],
) -> tuple[int, int]:
    user_id = row.get("id")
    if not isinstance(user_id, str) or not user_id:
        return 0, 0

    tz = _safe_timezone(row.get("timezone"))
    local_now = datetime.now(tz)
    raw_hour = row.get("notification_hour", 6)
    target_hour = raw_hour if isinstance(raw_hour, int) and not isinstance(raw_hour, bool) else 6
    if local_now.hour < target_hour:
        return 0, 0

    raw_plan = row.get("chosen_plan")
    try:
        plan_type = PlanType(str(raw_plan)) if raw_plan else PlanType.CHRONOLOGICAL
    except ValueError:
        plan_type = PlanType.CHRONOLOGICAL

    raw_start = row.get("plan_start_date")
    try:
        plan_start_date = (
            date.fromisoformat(str(raw_start)) if raw_start else local_now.date()
        )
    except ValueError:
        plan_start_date = local_now.date()

    local_date = local_now.date()
    local_date_iso = local_date.isoformat()
    expected_day = compute_expected_day(plan_start_date, local_date)
    payload = _build_payload(
        plan_type=plan_type,
        expected_day=expected_day,
        app_url=app_url,
        plans_by_type=plans_by_type,
        bible_repo=bible_repo,
        cache=payload_cache,
    )

    sent = 0
    failed = 0

    email = row.get("email")
    notify_email = bool(row.get("notify_email", False))
    email_key = (user_id, NotificationChannel.EMAIL.value, local_date_iso)
    if (
        notify_email
        and mailer_config is not None
        and isinstance(email, str)
        and email.strip()
        and email_key not in sent_keys
    ):
        try:
            send_email_reminder(mailer_config, email.strip(), payload)
            _record_sent(
                client,
                user_id=user_id,
                channel=NotificationChannel.EMAIL,
                target_local_date=local_date,
                day_number=expected_day,
            )
            sent_keys.add(email_key)
            sent += 1
            logger.info("E-mail enviado para user_id=%s (dia %s).", user_id, expected_day)
        except Exception:
            failed += 1
            logger.exception("Falha ao enviar e-mail para user_id=%s.", user_id)

    notify_telegram = bool(row.get("notify_telegram", False))
    chat_id = _parse_chat_id(row.get("telegram_chat_id"))
    telegram_key = (user_id, NotificationChannel.TELEGRAM.value, local_date_iso)
    if (
        notify_telegram
        and telegram_token
        and chat_id is not None
        and telegram_key not in sent_keys
    ):
        try:
            send_telegram_reminder(telegram_token, chat_id, payload)
            _record_sent(
                client,
                user_id=user_id,
                channel=NotificationChannel.TELEGRAM,
                target_local_date=local_date,
                day_number=expected_day,
            )
            sent_keys.add(telegram_key)
            sent += 1
            logger.info("Telegram enviado para user_id=%s (dia %s).", user_id, expected_day)
        except Exception:
            failed += 1
            logger.exception("Falha ao enviar Telegram para user_id=%s.", user_id)

    return sent, failed


def main() -> int:
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    supabase_secret_key = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
    if not supabase_url or not supabase_secret_key:
        logger.error("Variáveis SUPABASE_URL e SUPABASE_SECRET_KEY são obrigatórias.")
        return 1

    app_url = os.environ.get("APP_URL", DEFAULT_APP_URL).strip() or DEFAULT_APP_URL
    mailer_config = _load_mailer_config()
    telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()

    if mailer_config is None and not telegram_token:
        logger.warning(
            "Nenhum canal configurado (SMTP_USER/SMTP_PASSWORD ou TELEGRAM_BOT_TOKEN)."
        )
        return 0

    client = create_client(supabase_url, supabase_secret_key)
    plans_by_type: dict[PlanType, dict[int, DailyPlanEntry]] = {
        plan: {int(entry.day): entry for entry in load_plan_entries(PLANS_DIR, plan)}
        for plan in PlanType
    }
    bible_repo = SQLiteBibleRepository(BIBLE_DB_PATH)
    payload_cache: dict[tuple[PlanType, DayNumber], NotificationPayload] = {}

    since_date = datetime.now(UTC).date() - timedelta(days=1)
    sent_keys = _fetch_recent_sent_keys(client, since_date)

    profiles_resp = (
        client.table("profiles")
        .select(
            "id,email,chosen_plan,plan_start_date,timezone,"
            "notify_email,notify_telegram,telegram_chat_id,notification_hour"
        )
        .or_("notify_email.eq.true,notify_telegram.eq.true")
        .execute()
    )

    total_sent = 0
    total_failed = 0
    for row in profiles_resp.data:
        if not isinstance(row, dict):
            continue
        sent, failed = _process_profile(
            row,
            client=client,
            mailer_config=mailer_config,
            telegram_token=telegram_token,
            app_url=app_url,
            plans_by_type=plans_by_type,
            bible_repo=bible_repo,
            payload_cache=payload_cache,
            sent_keys=sent_keys,
        )
        total_sent += sent
        total_failed += failed

    logger.info("Execução concluída: enviados=%d, falhas=%d.", total_sent, total_failed)
    return 1 if total_failed > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
