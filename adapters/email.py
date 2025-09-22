from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

from dotenv import load_dotenv
from infra.telemetry import record_send_result, track_send

"""SMTP email adapter (simulated)."""

load_dotenv()
logger = logging.getLogger(__name__)

EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.example.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME", "user@example.com")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "password")
EMAIL_FROM = os.getenv("EMAIL_FROM", "notifications@example.com")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").strip().lower() in ("1", "true", "yes")


class EmailAdapter:
    def __init__(
        self,
        host: str = EMAIL_HOST,
        port: int = EMAIL_PORT,
        username: str = EMAIL_USERNAME,
        password: str = EMAIL_PASSWORD,
        from_email: str = EMAIL_FROM,
        use_tls: bool = EMAIL_USE_TLS,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.from_email = from_email
        self.use_tls = use_tls

    async def send_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        cc: Optional[List[str]] = None,
        bcc: Optional[List[str]] = None,
        attachments: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, str]:
        with track_send("email"):
            logger.info(
                "SMTP (simulated) -> to=%s subject=%s host=%s port=%s tls=%s",
                to_email, subject, self.host, self.port, self.use_tls,
            )
            if cc:
                logger.info("SMTP (simulated) CC: %s", ", ".join(cc))
            if bcc:
                logger.info("SMTP (simulated) BCC: %s", ", ".join(bcc))
            if attachments:
                logger.info("SMTP (simulated) attachments=%s", len(attachments))

            record_send_result("email", "success")

            return {
                "message_id": "smtp_simulated_123456",
                "status": "sent",
                "provider": "smtp",
                "to": to_email,
                "from": self.from_email,
            }
