from __future__ import annotations

import logging
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx

from .config import AppConfig

logger = logging.getLogger("nl_job_hunter.notify")


def _read(paths: dict[str, Path], key: str, fallback: str = "") -> str:
    path = paths.get(key)
    if not path or not Path(path).is_file():
        return fallback
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return fallback


def _send_email(markdown: str, html: str, count: int, config: AppConfig) -> str:
    if not config.notifications.email.enabled:
        return "disabled"
    host = os.getenv("SMTP_HOST", "").strip()
    sender = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USER", "").strip()
    recipients = [
        value.strip()
        for value in os.getenv("REPORT_EMAIL_TO", "").split(",")
        if value.strip()
    ]
    if not host or not sender or not recipients:
        return "skipped: SMTP_HOST, SMTP_FROM/REPORT_EMAIL_TO not configured"
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    message = EmailMessage()
    message["Subject"] = (
        f"{config.notifications.email.subject_prefix} {count} new jobs — "
        f"{__import__('datetime').date.today().isoformat()}"
    )
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(markdown)
    if html:
        message.add_alternative(html, subtype="html")
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=30) as smtp:
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                smtp.ehlo()
                if port != 25:
                    smtp.starttls()
                    smtp.ehlo()
                if username:
                    smtp.login(username, password)
                smtp.send_message(message)
        return f"sent to {len(recipients)} recipient(s)"
    except Exception as exc:
        logger.warning("Email delivery failed: %s", exc)
        return f"error: {exc}"


def _telegram_text(jobs: list[dict[str, Any]], config: AppConfig) -> str:
    lines = [f"{config.report.title} — {len(jobs)} jobs", ""]
    for index, job in enumerate(jobs[:12], 1):
        lines.append(
            f"{index}. {job.get('title')} — {job.get('company')} "
            f"({job.get('location') or 'NL'}) · {float(job.get('score') or 0):.0f}/100"
        )
        lines.append(str(job.get("url") or ""))
        lines.append("")
    if len(jobs) > 12:
        lines.append(f"+ {len(jobs) - 12} more in the daily report.")
    return "\n".join(lines)


def _send_telegram(jobs: list[dict[str, Any]], config: AppConfig) -> str:
    if not config.notifications.telegram.enabled:
        return "disabled"
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return "skipped: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not configured"
    text = _telegram_text(jobs, config)
    try:
        chunks = [text[i : i + 3900] for i in range(0, len(text), 3900)] or [text]
        for chunk in chunks:
            response = httpx.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": chunk,
                    "disable_web_page_preview": config.notifications.telegram.disable_web_page_preview,
                },
                timeout=20,
            )
            response.raise_for_status()
        return f"sent {len(chunks)} message(s)"
    except Exception as exc:
        logger.warning("Telegram delivery failed: %s", exc)
        return f"error: {exc}"


def send_notifications(
    jobs: list[dict[str, Any]], paths: dict[str, Path], config: AppConfig
) -> dict[str, str]:
    markdown = _read(paths, "markdown", "No report generated.")
    html = _read(paths, "html", "")
    return {
        "email": _send_email(markdown, html, len(jobs), config),
        "telegram": _send_telegram(jobs, config),
    }
