"""
Email notification provider adapters.
Implements the adapter pattern for different email providers.
"""
import asyncio
import logging
from abc import ABC, abstractmethod
import httpx


logger = logging.getLogger(__name__)


class EmailProvider(ABC):
    """Abstract base class for email providers"""
    
    @abstractmethod
    async def send_email(self, to_email: str, subject: str, body: str) -> bool:
        """Send email notification"""
        pass


class MockEmailProvider(EmailProvider):
    """Mock email provider for testing and development"""
    
    async def send_email(self, to_email: str, subject: str, body: str) -> bool:
        logger.info(f"MOCK EMAIL - To: {to_email}, Subject: {subject}")
        await asyncio.sleep(0.1)  # Simulate network delay
        return True


class SendGridEmailProvider(EmailProvider):
    """SendGrid email provider implementation"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.sendgrid.com/v3"
    
    async def send_email(self, to_email: str, subject: str, body: str) -> bool:
        """Send email via SendGrid API"""
        try:
            payload = {
                "personalizations": [
                    {
                        "to": [{"email": to_email}],
                        "subject": subject
                    }
                ],
                "from": {"email": "noreply@mybambu.com", "name": "MyBambu"},
                "content": [
                    {
                        "type": "text/html",
                        "value": body
                    }
                ]
            }
            
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.base_url}/mail/send",
                    json=payload,
                    headers=headers,
                    timeout=30.0
                )
                
                if response.status_code == 202:
                    logger.info(f"Email sent successfully via SendGrid to {to_email}")
                    return True
                else:
                    logger.error(f"SendGrid API error: {response.status_code} - {response.text}")
                    return False
                    
        except Exception as e:
            logger.error(f"Failed to send email via SendGrid: {e}")
            return False