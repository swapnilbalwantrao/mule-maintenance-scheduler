"""Best-effort notifications. Never raises; a failed notification must not
stop or fail a scheduled stop/start job."""
from __future__ import annotations

import logging
import smtplib
from email.mime.text import MIMEText

import config

logger = logging.getLogger("notifier")


def notify(subject: str, body: str) -> None:
    """Log always; send email only if SMTP + recipients are configured.

    All failures are swallowed and logged so processing continues.
    """
    logger.info("NOTIFY: %s | %s", subject, body)
    if not (config.SMTP_HOST and config.NOTIFY_TO):
        return
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = config.NOTIFY_FROM
        msg["To"] = config.NOTIFY_TO
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
            if config.SMTP_USER:
                smtp.starttls()
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.sendmail(
                config.NOTIFY_FROM,
                [a.strip() for a in config.NOTIFY_TO.split(",") if a.strip()],
                msg.as_string(),
            )
    except Exception as exc:  # noqa: BLE001 - best-effort by design
        logger.warning("Email notification failed (ignored): %s", exc)
