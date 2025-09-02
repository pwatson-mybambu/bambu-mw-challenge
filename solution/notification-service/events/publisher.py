"""
Event publisher for notification service.
Publishes events to message brokers (RabbitMQ/Redis) for event-driven communication.
"""
import json
import logging
from abc import ABC, abstractmethod
from typing import Dict, Any
from uuid import uuid4

import redis.asyncio as redis
from core.models import NotificationEvent
from utils.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class EventPublisher(ABC):
    """Abstract event publisher interface"""
    
    @abstractmethod
    async def publish(self, event: NotificationEvent, routing_key: str = None) -> bool:
        """Publish event to message broker"""
        pass
    
    @abstractmethod
    async def close(self):
        """Close publisher connection"""
        pass


class RedisEventPublisher(EventPublisher):
    """Redis-based event publisher using pub/sub"""
    
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self._client = None
    
    async def _get_client(self):
        """Get Redis client"""
        if self._client is None:
            self._client = redis.from_url(self.redis_url)
        return self._client
    
    async def publish(self, event: NotificationEvent, routing_key: str = None) -> bool:
        """Publish event to Redis channel"""
        try:
            client = await self._get_client()
            channel = routing_key or f"notifications.{event.event_type}"
            
            # Serialize event
            event_data = {
                "event_id": str(event.event_id),
                "event_type": event.event_type,
                "aggregate_id": event.aggregate_id,
                "user_id": event.user_id,
                "correlation_id": event.correlation_id,
                "causation_id": event.causation_id,
                "payload": event.payload,
                "data": event.data,
                "timestamp": event.timestamp.isoformat(),
                "version": event.version
            }
            
            # Publish to channel
            subscribers = await client.publish(channel, json.dumps(event_data))
            
            logger.info(
                f"Published event to Redis channel",
                event_id=str(event.event_id),
                event_type=event.event_type,
                channel=channel,
                subscribers=subscribers
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to publish event to Redis: {e}", exc_info=True)
            return False
    
    async def close(self):
        """Close Redis connection"""
        if self._client:
            await self._client.close()


class RabbitMQEventPublisher(EventPublisher):
    """RabbitMQ-based event publisher (placeholder implementation)"""
    
    def __init__(self, rabbitmq_url: str):
        self.rabbitmq_url = rabbitmq_url
        self._connection = None
        self._channel = None
    
    async def publish(self, event: NotificationEvent, routing_key: str = None) -> bool:
        """Publish event to RabbitMQ exchange"""
        # This would use aio-pika or similar library in production
        logger.info(f"Would publish event to RabbitMQ: {event.event_type}")
        return True
    
    async def close(self):
        """Close RabbitMQ connection"""
        if self._connection:
            await self._connection.close()


class NotificationEventPublisher:
    """High-level notification event publisher"""
    
    def __init__(self, publisher: EventPublisher):
        self.publisher = publisher
    
    async def publish_notification_requested(
        self,
        user_id: int,
        template_name: str,
        context: Dict[str, Any],
        correlation_id: str = None
    ) -> bool:
        """Publish notification requested event"""
        event = NotificationEvent(
            event_type="notification.requested",
            aggregate_id=f"notification_{uuid4()}",
            user_id=user_id,
            correlation_id=correlation_id,
            payload={
                "template_name": template_name,
                "context": context
            },
            data={"source": "notification-service"}
        )
        
        return await self.publisher.publish(event, "notifications.requested")
    
    async def publish_notification_sent(
        self,
        notification_id: int,
        user_id: int,
        template_name: str,
        provider: str,
        correlation_id: str = None
    ) -> bool:
        """Publish notification sent event"""
        event = NotificationEvent(
            event_type="notification.sent",
            aggregate_id=f"notification_{notification_id}",
            user_id=user_id,
            correlation_id=correlation_id,
            payload={
                "notification_id": notification_id,
                "template_name": template_name,
                "provider": provider
            },
            data={"source": "notification-service"}
        )
        
        return await self.publisher.publish(event, "notifications.sent")
    
    async def publish_notification_failed(
        self,
        notification_id: int,
        user_id: int,
        template_name: str,
        error_message: str,
        correlation_id: str = None
    ) -> bool:
        """Publish notification failed event"""
        event = NotificationEvent(
            event_type="notification.failed",
            aggregate_id=f"notification_{notification_id}",
            user_id=user_id,
            correlation_id=correlation_id,
            payload={
                "notification_id": notification_id,
                "template_name": template_name,
                "error_message": error_message
            },
            data={"source": "notification-service"}
        )
        
        return await self.publisher.publish(event, "notifications.failed")
    
    async def publish_user_preferences_updated(
        self,
        user_id: int,
        preferences: Dict[str, Any],
        correlation_id: str = None
    ) -> bool:
        """Publish user preferences updated event"""
        event = NotificationEvent(
            event_type="user.preferences.updated",
            aggregate_id=f"user_{user_id}",
            user_id=user_id,
            correlation_id=correlation_id,
            payload={
                "preferences": preferences
            },
            data={"source": "notification-service"}
        )
        
        return await self.publisher.publish(event, "users.preferences.updated")
    
    async def close(self):
        """Close publisher"""
        await self.publisher.close()


def get_event_publisher() -> NotificationEventPublisher:
    """Factory function to get event publisher"""
    # Use Redis by default, could be configured
    redis_publisher = RedisEventPublisher(settings.redis_url)
    return NotificationEventPublisher(redis_publisher)