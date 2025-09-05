from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv


"""Firebase push adapter (simulated).

This module provides a minimal, non-functional Firebase adapter that *simulates*
sending push notifications. It logs the intent and returns a fake response.
"""

# Load environment variables for local/dev usage (harmless in Docker)
load_dotenv()

logger = logging.getLogger(__name__)

# Firebase config
FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "firebase_api_key")


class PushAdapter:
    """Simulated Firebase push adapter.

    Args:
        firebase_api_key: Firebase API key (simulated).
    """

    def __init__(self, firebase_api_key: str = FIREBASE_API_KEY) -> None:
        self.firebase_api_key = firebase_api_key

    async def send_push(
        self,
        device_token: str,
        title: str,
        body: str,
        data: Optional[Dict[str, Any]] = None,
        badge: Optional[int] = None,
        sound: Optional[str] = "default",
        ttl: Optional[int] = None,
        priority: str = "high",
    ) -> Dict[str, str]:
        """Simulate sending a push notification via Firebase.

        Args:
            device_token: Target device token.
            title: Notification title.
            body: Notification body.
            data: Optional custom payload.
            badge: Optional badge count.
            sound: Optional sound name.
            ttl: Optional time-to-live in seconds.
            priority: Delivery priority ("high" or "normal").

        Returns:
            A fake Firebase response dictionary.
        """
        logger.info(
            "Firebase (simulated) -> token=%s... title=%s priority=%s",
            device_token[:8],
            title,
            priority,
        )
        if data:
            logger.info("Firebase (simulated) data=%s", data)
        if badge is not None:
            logger.info("Firebase (simulated) badge=%s", badge)
        if sound:
            logger.info("Firebase (simulated) sound=%s", sound)
        if ttl is not None:
            logger.info("Firebase (simulated) ttl=%s", ttl)

        result = {
            "message_id": "firebase_simulated_123456",
            "status": "sent",
            "provider": "firebase",
            "token": device_token,
        }

        return result

    async def send_push_to_multiple(
        self,
        device_tokens: List[str],
        title: str,
        body: str,
        data: Optional[Dict[str, Any]] = None,
        badge: Optional[int] = None,
        sound: Optional[str] = "default",
        ttl: Optional[int] = None,
        priority: str = "high",
    ) -> Dict[str, Any]:
        """Simulate sending a push to multiple device tokens (sequential).

        Args:
            device_tokens: List of device tokens.
            title: Notification title.
            body: Notification body.
            data: Optional custom payload.
            badge: Optional badge count.
            sound: Optional sound name.
            ttl: Optional time-to-live in seconds.
            priority: Delivery priority.

        Returns:
            Aggregated fake results (all simulated as successful).
        """
        logger.info("Firebase (simulated) -> sending to %s devices", len(device_tokens))

        results: List[Dict[str, str]] = []
        for token in device_tokens:
            res = await self.send_push(
                token, title, body, data, badge, sound, ttl, priority
            )
            results.append(res)

        summary = {
            "success_count": len(results),
            "failure_count": 0,
            "results": results,
        }

        return summary
