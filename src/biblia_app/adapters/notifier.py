from __future__ import annotations

import html
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from biblia_app.domain.models import DayNumber, PlanType


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    day_number: DayNumber
    plan_type: PlanType
    raw_reference: str
    estimated_minutes: int
    opening_verse_ref: str
    opening_verse_text: str
    app_url: str


@dataclass(frozen=True, slots=True)
class MailerConfig:
    smtp_host: str
    smtp_port: int
    username: str
    password: str


def format_telegram_html(payload: NotificationPayload) -> str:
    plan_label = "Cronológico" if payload.plan_type == PlanType.CHRONOLOGICAL else "Sequencial"
    ref = html.escape(payload.raw_reference)
    v_ref = html.escape(payload.opening_verse_ref)
    v_txt = html.escape(payload.opening_verse_text)
    url = html.escape(payload.app_url)
    return (
        f"📖 <b>Logos 365 · Dia {payload.day_number} de 365</b>\n"
        f"<i>Plano {plan_label} · ~{payload.estimated_minutes} min de leitura</i>\n\n"
        f"<b>Leitura de hoje:</b> {ref}\n\n"
        f"<blockquote>\"{v_txt}\"\n— {v_ref} (BLIVRE)</blockquote>\n\n"
        f"👉 <a href=\"{url}\">Abrir leitura no Logos 365</a>"
    )


def send_email_reminder(
    config: MailerConfig,
    to_email: str,
    payload: NotificationPayload,
) -> None:
    plan_label = "Cronológico" if payload.plan_type == PlanType.CHRONOLOGICAL else "Sequencial"
    msg = EmailMessage()
    msg["Subject"] = f"📖 Logos 365 · Dia {payload.day_number}: {payload.raw_reference}"
    msg["From"] = f"Logos 365 <{config.username}>"
    msg["To"] = to_email

    plain = (
        f"Bom dia!\n\n"
        f"Logos 365 — Dia {payload.day_number} de 365 (Plano {plan_label})\n"
        f"Leitura de hoje: {payload.raw_reference} (~{payload.estimated_minutes} min)\n\n"
        f"\"{payload.opening_verse_text}\"\n"
        f"— {payload.opening_verse_ref} (BLIVRE)\n\n"
        f"Abrir no app: {payload.app_url}\n"
    )
    msg.set_content(plain)

    ref = html.escape(payload.raw_reference)
    v_ref = html.escape(payload.opening_verse_ref)
    v_txt = html.escape(payload.opening_verse_text)
    url = html.escape(payload.app_url)
    html_body = f"""
    <html>
      <body style="font-family:Georgia,serif;background:#FAF8F5;color:#1F2421;padding:24px;">
        <div style="max-width:560px;margin:0 auto;background:#FFFFFF;border-radius:12px;
                    padding:24px;border:1px solid #E6E1D6;">
          <h2 style="color:#2D6A4F;margin-top:0;">📖 Logos 365 · Dia {payload.day_number}/365</h2>
          <p style="color:#4B5563;margin-top:-8px;">
            Plano {plan_label} · ~{payload.estimated_minutes} min de leitura
          </p>
          <p style="font-size:16px;"><strong>Leitura de hoje:</strong> {ref}</p>
          <blockquote style="border-left:4px solid #2D6A4F;margin:16px 0;padding:8px 14px;
                             background:#FAF8F5;font-style:italic;">
            "{v_txt}"<br>
            <strong style="font-style:normal;color:#2D6A4F;">— {v_ref} (BLIVRE)</strong>
          </blockquote>
          <p style="margin-top:20px;">
            <a href="{url}" style="display:inline-block;background:#2D6A4F;color:#FFFFFF;
                                   text-decoration:none;padding:12px 20px;border-radius:8px;
                                   font-weight:bold;">
              Abrir leitura e concluir dia
            </a>
          </p>
        </div>
      </body>
    </html>
    """
    msg.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, context=context, timeout=20) as smtp:
        smtp.login(config.username, config.password)
        smtp.send_message(msg)


def send_telegram_reminder(
    bot_token: str,
    chat_id: int,
    payload: NotificationPayload,
) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    response = httpx.post(
        url,
        json={
            "chat_id": chat_id,
            "text": format_telegram_html(payload),
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
        timeout=15.0,
    )
    response.raise_for_status()
