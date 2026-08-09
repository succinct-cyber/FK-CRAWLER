"""Optional email alerting, triggered when a crawl run detects new books or
significant changes. Disabled by default (``ALERT_EMAIL_ENABLED=false``) so
the project runs out of the box without SMTP credentials; logging always
happens regardless, satisfying the "logging and alerting" requirement even
with email off.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import Settings, get_settings
from app.crawler.crawler import CrawlSummary
from app.logging_config import get_logger

logger = get_logger(__name__)


def notify(summary: CrawlSummary, settings: Settings | None = None) -> None:
    """Log a summary of the run and, if configured, email it too."""
    settings = settings or get_settings()

    if summary.new_books or summary.updated_books or summary.removed_books:
        logger.info(
            "ALERT: crawl detected %d new, %d updated, %d removed books",
            summary.new_books,
            summary.updated_books,
            summary.removed_books,
        )
    else:
        logger.info("Crawl finished with no changes detected.")

    if not settings.alert_email_enabled:
        return

    if not all([settings.smtp_host, settings.alert_email_from, settings.alert_email_to]):
        logger.warning("ALERT_EMAIL_ENABLED is true but SMTP settings are incomplete; skipping email")
        return

    _send_email(summary, settings)


def _send_email(summary: CrawlSummary, settings: Settings) -> None:
    if not settings.smtp_host or not settings.alert_email_from or not settings.alert_email_to:
        logger.warning("Incomplete SMTP settings; skipping email")
        return
    message = EmailMessage()
    message["Subject"] = (
        f"[FK Crawler] {summary.new_books} new, {summary.updated_books} updated, "
        f"{summary.removed_books} removed"
    )
    message["From"] = settings.alert_email_from
    message["To"] = settings.alert_email_to
    message.set_content(
        "Crawl run summary\n"
        f"  Scanned:  {summary.books_scanned}\n"
        f"  New:      {summary.new_books}\n"
        f"  Updated:  {summary.updated_books}\n"
        f"  Removed:  {summary.removed_books}\n"
        f"  Errors:   {summary.fetch_errors}\n"
    )

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
        logger.info("Alert email sent to %s", settings.alert_email_to)
    except (smtplib.SMTPException, OSError):
        logger.exception("Failed to send alert email")
