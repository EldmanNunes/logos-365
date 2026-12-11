from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any

import httpx
import pytest

from biblia_app.adapters.notifier import (
    MailerConfig,
    NotificationPayload,
    format_telegram_html,
    send_email_reminder,
    send_telegram_reminder,
)
from biblia_app.domain.models import PlanType


def _sample_payload(*, plan_type: PlanType = PlanType.CHRONOLOGICAL) -> NotificationPayload:
    return NotificationPayload(
        day_number=42,
        plan_type=plan_type,
        raw_reference="Salmos 23 & 24 <Teste>",
        estimated_minutes=6,
        opening_verse_ref="Salmos 23:1",
        opening_verse_text="O SENHOR é o meu pastor <nada me faltará>.",
        app_url="https://logos-365.streamlit.app/?day=42&plan=cronologico",
    )


def test_format_telegram_html_escapes_special_characters() -> None:
    cron_html = format_telegram_html(_sample_payload(plan_type=PlanType.CHRONOLOGICAL))
    assert "Dia 42 de 365" in cron_html
    assert "Plano Cronológico" in cron_html
    assert "Salmos 23 &amp; 24 &lt;Teste&gt;" in cron_html
    assert "&lt;nada me faltará&gt;" in cron_html
    assert "<script>" not in cron_html

    seq_html = format_telegram_html(_sample_payload(plan_type=PlanType.SEQUENTIAL))
    assert "Plano Sequencial" in seq_html


def test_send_email_reminder_uses_smtp_ssl_and_escapes_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class _FakeSMTP:
        def __init__(self, host: str, port: int, *, context: object, timeout: int) -> None:
            captured["host"] = host
            captured["port"] = port
            captured["timeout"] = timeout

        def __enter__(self) -> _FakeSMTP:
            return self

        def __exit__(self, *args: object) -> None:
            captured["closed"] = True

        def login(self, user: str, credential: str) -> None:
            captured["login"] = (user, credential)

        def send_message(self, msg: EmailMessage) -> None:
            captured["message"] = msg

    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)

    sample_input = "dummy-value-for-test"
    config = MailerConfig(
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        username="remetente@example.com",
        password=sample_input,
    )
    payload = _sample_payload()
    send_email_reminder(config, "leitor@example.com", payload)

    assert captured["host"] == "smtp.gmail.com"
    assert captured["port"] == 465
    assert captured["closed"] is True
    assert captured["login"] == ("remetente@example.com", sample_input)

    sent_msg = captured["message"]
    assert isinstance(sent_msg, EmailMessage)
    assert sent_msg["To"] == "leitor@example.com"
    assert "Dia 42" in sent_msg["Subject"]

    html_part = sent_msg.get_body(preferencelist=("html",))
    assert html_part is not None
    html_content = html_part.get_content()
    assert isinstance(html_content, str)
    assert "Salmos 23 &amp; 24 &lt;Teste&gt;" in html_content


def test_send_telegram_reminder_posts_html_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class _FakeResponse:
        def raise_for_status(self) -> None:
            captured["status_checked"] = True

    def _fake_post(url: str, *, json: dict[str, Any], timeout: float) -> _FakeResponse:
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return _FakeResponse()

    monkeypatch.setattr(httpx, "post", _fake_post)

    sample_input = "bot-123-dummy"
    send_telegram_reminder(sample_input, 987654321, _sample_payload())

    assert captured["url"] == f"https://api.telegram.org/bot{sample_input}/sendMessage"
    assert captured["json"]["chat_id"] == 987654321
    assert captured["json"]["parse_mode"] == "HTML"
    assert "Dia 42 de 365" in captured["json"]["text"]
    assert captured["status_checked"] is True


def test_send_telegram_reminder_raises_on_http_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = httpx.Request("POST", "https://api.telegram.org/botx/sendMessage")
    response = httpx.Response(403, request=request)

    class _ErrorResponse:
        def raise_for_status(self) -> None:
            raise httpx.HTTPStatusError("Forbidden", request=request, response=response)

    def _fake_post(url: str, *, json: dict[str, Any], timeout: float) -> _ErrorResponse:
        return _ErrorResponse()

    monkeypatch.setattr(httpx, "post", _fake_post)

    sample_input = "bot-123-dummy"
    with pytest.raises(httpx.HTTPStatusError):
        send_telegram_reminder(sample_input, 987654321, _sample_payload())
