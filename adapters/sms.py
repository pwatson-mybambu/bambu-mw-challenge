from __future__ import annotations

import logging
import os
from typing import Dict, Optional

from dotenv import load_dotenv
from infra.telemetry import record_send_result, track_send

"""Twilio SMS adapter (simulated)."""

load_dotenv()
logger = logging.getLogger(__name__)

SMS_ACCOUNT_SID = os.getenv("SMS_ACCOUNT_SID", "account_sid")
SMS_AUTH_TOKEN = os.getenv("SMS_AUTH_TOKEN", "auth_token")
SMS_FROM_NUMBER = os.getenv("SMS_FROM_NUMBER", "+15551234567")


class SMSAdapter:
    def __init__(
        self,
        account_sid: str = SMS_ACCOUNT_SID,
        auth_token: str = SMS_AUTH_TOKEN,
        from_number: str = SMS_FROM_NUMBER,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number

    async def send_sms(
        self,
        to_number: str,
        message: str,
        media_url: Optional[str] = None,
    ) -> Dict[str, str]:
        with track_send("sms"):
            logger.info("Twilio (simulated) -> to=%s from=%s", to_number, self.from_number)
            logger.info("Twilio (simulated) message: %s", message[:120])
            if media_url:
                logger.info("Twilio (simulated) media_url=%s", media_url)

            record_send_result("sms", "success")

            return {
                "message_id": "twilio_simulated_123456",
                "status": "sent",
                "provider": "twilio",
                "to": to_number,
                "from": self.from_number,
            }
