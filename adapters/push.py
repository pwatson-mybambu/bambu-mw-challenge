from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from infra.telemetry import record_send_result, track_send

"""Firebase push adapter (simulated)."""

load_dotenv()
logger = logging.getLogger(__name__)

FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "firebase_api_key")


class PushAdapter:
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
        with track_send("push"):
            logger.info("Firebase (simulated) -> token=%s... title=%s priority=%s", device_token[:8], title, priority)
            if data:
                logger.info("Firebase (simulated) data=%s", data)
            if badge is not None:
                logger.info("Firebase (simulated) badge=%s", badge)
            if sound:
                logger.info("Firebase (simulated) sound=%s", sound)
            if ttl is not None:
                logger.info("Firebase (simulated) ttl=%s", ttl)

            record_send_result("push", "success")

            return {
                "message_id": "firebase_simulated_123456",
                "status": "sent",
                "provider": "firebase",
                "token": device_token,
            }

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
        logger.info("Firebase (simulated) -> sending to %s devices", len(device_tokens))
        results: List[Dict[str, str]] = []
        for token in device_tokens:
            res = await self.send_push(token, title, body, data, badge, sound, ttl, priority)
            results.append(res)
        return {"success_count": len(results), "failure_count": 0, "results": results}
