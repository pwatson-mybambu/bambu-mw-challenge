from __future__ import annotations

import logging
import os
from typing import Dict, Optional

from dotenv import load_dotenv


"""Twilio SMS adapter (simulated).

This module provides a minimal, non-functional Twilio SMS adapter that *simulates*
sending messages. It logs intent and returns a fake response.
"""

# Load environment variables for local/dev usage (harmless in Docker)
load_dotenv()

logger = logging.getLogger(__name__)

# Twilio config
SMS_ACCOUNT_SID = os.getenv("SMS_ACCOUNT_SID", "account_sid")
SMS_AUTH_TOKEN = os.getenv("SMS_AUTH_TOKEN", "auth_token")
SMS_FROM_NUMBER = os.getenv("SMS_FROM_NUMBER", "+15551234567")


class SMSAdapter:
    """Simulated Twilio SMS adapter.

    Args:
        account_sid: Twilio Account SID.
        auth_token: Twilio Auth Token.
        from_number: Sender phone number in E.164 format.
    """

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
        """Simulate sending an SMS via Twilio.

        Notes:
            - This is a no-op implementation: it does not call Twilio APIs.
            - It only logs parameters and returns a fake success payload.

        Args:
            to_number: Recipient phone number (E.164).
            message: SMS text.
            media_url: Optional media URL for MMS.

        Returns:
            A fake Twilio-like response dictionary.
        """
        logger.info("Twilio (simulated) -> to=%s from=%s", to_number, self.from_number)
        logger.info("Twilio (simulated) message: %s", message[:120])
        if media_url:
            logger.info("Twilio (simulated) media_url=%s", media_url)

        result = {
            "message_id": "twilio_simulated_123456",
            "status": "sent",
            "provider": "twilio",
            "to": to_number,
            "from": self.from_number,
        }

        return result
