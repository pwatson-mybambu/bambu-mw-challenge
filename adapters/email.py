from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

from dotenv import load_dotenv


"""SMTP email adapter (simulated).

This module provides a minimal, non-functional SMTP adapter that *simulates*
sending emails. It logs the intent and returns a fake provider response.
"""

# Load environment variables for local/dev usage (harmless in Docker)
load_dotenv()

logger = logging.getLogger(__name__)

# SMTP configuration from environment
EMAIL_HOST = os.getenv("EMAIL_HOST", "smtp.example.com")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USERNAME = os.getenv("EMAIL_USERNAME", "user@example.com")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "password")
EMAIL_FROM = os.getenv("EMAIL_FROM", "notifications@example.com")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "true").strip().lower() in ("1", "true", "yes")


class EmailAdapter:
    """Simulated SMTP email adapter.

    Args:
        host: SMTP server host.
        port: SMTP server port.
        username: SMTP username.
        password: SMTP password.
        from_email: Default "From" address.
        use_tls: Whether to use TLS (simulated flag).
    """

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
        """Simulate sending an email via SMTP.

        Notes:
            - This is a no-op implementation: it does not open sockets or send anything.
            - It only logs the parameters and returns a fake success response.

        Args:
            to_email: Recipient email address.
            subject: Email subject.
            body: Email body (plain text or HTML).
            cc: Optional CC addresses.
            bcc: Optional BCC addresses.
            attachments: Optional attachment metadata.

        Returns:
            A fake provider response dictionary.
        """
        logger.info(
            "SMTP (simulated) -> to=%s subject=%s host=%s port=%s tls=%s",
            to_email,
            subject,
            self.host,
            self.port,
            self.use_tls,
        )

        if cc:
            logger.info("SMTP (simulated) CC: %s", ", ".join(cc))
        if bcc:
            logger.info("SMTP (simulated) BCC: %s", ", ".join(bcc))
        if attachments:
            logger.info("SMTP (simulated) attachments=%s", len(attachments))

        # Simulated success response
        result = {
            "message_id": "smtp_simulated_123456",
            "status": "sent",
            "provider": "smtp",
            "to": to_email,
            "from": self.from_email,
        }

        return result
