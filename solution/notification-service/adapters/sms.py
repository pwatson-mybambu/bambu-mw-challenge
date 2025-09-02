"""
SMS notification provider adapters.
Implements the adapter pattern for different SMS providers.
"""
import asyncio
import logging
from abc import ABC, abstractmethod
import httpx


logger = logging.getLogger(__name__)


class SMSProvider(ABC):
    """Abstract base class for SMS providers"""
    
    @abstractmethod
    async def send_sms(self, phone_number: str, message: str) -> bool:
        """Send SMS notification"""
        pass


class MockSMSProvider(SMSProvider):
    """Mock SMS provider for testing and development"""
    
    async def send_sms(self, phone_number: str, message: str) -> bool:
        logger.info(f"MOCK SMS - To: {phone_number}, Message: {message[:50]}...")
        await asyncio.sleep(0.1)
        return True


class TwilioSMSProvider(SMSProvider):
    """Twilio SMS provider implementation"""
    
    def __init__(self, account_sid: str, auth_token: str, from_number: str):
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.base_url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}"
    
    async def send_sms(self, phone_number: str, message: str) -> bool:
        """Send SMS via Twilio API"""
        try:
            payload = {
                "From": self.from_number,
                "To": phone_number,
                "Body": message
            }
            
            auth = (self.account_sid, self.auth_token)
            
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.base_url}/Messages.json",
                    data=payload,
                    auth=auth,
                    timeout=30.0
                )
                
                if response.status_code == 201:
                    logger.info(f"SMS sent successfully via Twilio to {phone_number}")
                    return True
                else:
                    logger.error(f"Twilio API error: {response.status_code} - {response.text}")
                    return False
                    
        except Exception as e:
            logger.error(f"Failed to send SMS via Twilio: {e}")
            return False