"""
Event consumer for notification service.
Consumes events from message brokers for event-driven communication.
"""
import json
import logging
from abc import ABC, abstractmethod
from typing import Callable
from datetime import datetime

import redis.asyncio as redis
from core.models import NotificationEvent, NotificationRequest, UserContext
from utils.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class EventConsumer(ABC):
    """Abstract event consumer interface"""
    
    @abstractmethod
    async def subscribe(self, channel: str, handler: Callable[[NotificationEvent], None]):
        """Subscribe to events on a channel"""
        pass
    
    @abstractmethod
    async def start(self):
        """Start consuming events"""
        pass
    
    @abstractmethod
    async def stop(self):
        """Stop consuming events"""
        pass


class RedisEventConsumer(EventConsumer):
    """Redis-based event consumer using pub/sub"""
    
    def __init__(self, redis_url: str):
        self.redis_url = redis_url
        self._client = None
        self._pubsub = None
        self._handlers = {}
        self._running = False
    
    async def _get_client(self):
        """Get Redis client"""
        if self._client is None:
            self._client = redis.from_url(self.redis_url)
        return self._client
    
    async def subscribe(self, channel: str, handler: Callable[[NotificationEvent], None]):
        """Subscribe to events on a channel"""
        self._handlers[channel] = handler
        
        if self._pubsub is None:
            client = await self._get_client()
            self._pubsub = client.pubsub()
        
        await self._pubsub.subscribe(channel)
        logger.info(f"Subscribed to Redis channel: {channel}")
    
    async def start(self):
        """Start consuming events"""
        if not self._pubsub:
            logger.warning("No subscriptions found, nothing to consume")
            return
        
        self._running = True
        logger.info("Starting Redis event consumer")
        
        try:
            async for message in self._pubsub.listen():
                if not self._running:
                    break
                
                if message['type'] == 'message':
                    await self._handle_message(message)
        except Exception as e:
            logger.error(f"Error in Redis consumer: {e}", exc_info=True)
        finally:
            self._running = False
    
    async def _handle_message(self, message):
        """Handle incoming message"""
        try:
            channel = message['channel'].decode('utf-8')
            data = json.loads(message['data'].decode('utf-8'))
            
            # Reconstruct event
            event = NotificationEvent(
                event_id=data['event_id'],
                event_type=data['event_type'],
                aggregate_id=data['aggregate_id'],
                user_id=data['user_id'],
                correlation_id=data.get('correlation_id'),
                causation_id=data.get('causation_id'),
                payload=data['payload'],
                data=data['data'],
                timestamp=datetime.fromisoformat(data['timestamp']),
                version=data['version']
            )
            
            # Find and call handler
            handler = self._handlers.get(channel)
            if handler:
                await handler(event)
            else:
                logger.warning(f"No handler found for channel: {channel}")
                
        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
    
    async def stop(self):
        """Stop consuming events"""
        self._running = False
        if self._pubsub:
            await self._pubsub.close()
        if self._client:
            await self._client.close()


class NotificationEventConsumer:
    """High-level notification event consumer"""
    
    def __init__(self, consumer: EventConsumer):
        self.consumer = consumer
        self.notification_service = None  # Will be injected
    
    def set_notification_service(self, notification_service):
        """Inject notification service dependency"""
        self.notification_service = notification_service
    
    async def setup_subscriptions(self):
        """Setup event subscriptions"""
        # Listen for user events from identity service
        await self.consumer.subscribe("users.created", self._handle_user_created)
        await self.consumer.subscribe("users.updated", self._handle_user_updated)
        
        # Listen for transaction events from payments service  
        await self.consumer.subscribe("transactions.completed", self._handle_transaction_completed)
        
        # Listen for system events
        await self.consumer.subscribe("system.broadcast", self._handle_system_broadcast)
    
    async def _handle_user_created(self, event: NotificationEvent):
        """Handle user created event - send welcome notification"""
        try:
            user_id = event.user_id
            user_data = event.payload
            
            logger.info(f"Handling user created event for user {user_id}")
            
            # Create user context from event data
            user_context = UserContext(
                user_id=user_id,
                email=user_data.get('email', ''),
                phone_number=user_data.get('phone_number'),
                device_token=user_data.get('device_token'),
                timezone=user_data.get('timezone', 'UTC'),
                is_active=user_data.get('is_active', True)
            )
            
            # Send welcome notification
            if self.notification_service:
                request = NotificationRequest(
                    user_id=user_id,
                    template_name="welcome_email",
                    context={
                        "user_name": user_data.get('first_name', 'User'),
                        "app_name": "MyBambu"
                    }
                )
                
                await self.notification_service.send_notification(request, user_context)
                logger.info(f"Welcome notification sent for user {user_id}")
            
        except Exception as e:
            logger.error(f"Error handling user created event: {e}", exc_info=True)
    
    async def _handle_user_updated(self, event: NotificationEvent):
        """Handle user updated event - may need to update preferences"""
        try:
            user_id = event.user_id
            logger.info(f"Handling user updated event for user {user_id}")
            
            # Could update cached user context here
            # Or trigger preference sync
            
        except Exception as e:
            logger.error(f"Error handling user updated event: {e}", exc_info=True)
    
    async def _handle_transaction_completed(self, event: NotificationEvent):
        """Handle transaction completed event - send transaction notification"""
        try:
            user_id = event.user_id
            transaction_data = event.payload
            
            logger.info(f"Handling transaction completed event for user {user_id}")
            
            # Create user context (in production, fetch from cache or identity service)
            user_context = UserContext(
                user_id=user_id,
                email=transaction_data.get('user_email', ''),
                phone_number=transaction_data.get('user_phone'),
                is_active=True
            )
            
            # Send transaction notification
            if self.notification_service:
                request = NotificationRequest(
                    user_id=user_id,
                    template_name="transaction_completed",
                    context={
                        "amount": str(transaction_data.get('amount', '0.00')),
                        "merchant": transaction_data.get('merchant_name', 'Unknown'),
                        "transaction_id": transaction_data.get('transaction_id', ''),
                        "date": transaction_data.get('created_at', '')
                    }
                )
                
                await self.notification_service.send_notification(request, user_context)
                logger.info(f"Transaction notification sent for user {user_id}")
            
        except Exception as e:
            logger.error(f"Error handling transaction completed event: {e}", exc_info=True)
    
    async def _handle_system_broadcast(self, event: NotificationEvent):
        """Handle system broadcast event - send to all users"""
        try:
            broadcast_data = event.payload
            logger.info(f"Handling system broadcast event: {broadcast_data.get('message_type')}")
            
            # In production, this would query user database and send to all active users
            # For now, just log the event
            logger.info(f"System broadcast: {broadcast_data}")
            
        except Exception as e:
            logger.error(f"Error handling system broadcast event: {e}", exc_info=True)
    
    async def start(self):
        """Start event consumer"""
        await self.setup_subscriptions()
        await self.consumer.start()
    
    async def stop(self):
        """Stop event consumer"""
        await self.consumer.stop()


def get_event_consumer() -> NotificationEventConsumer:
    """Factory function to get event consumer"""
    redis_consumer = RedisEventConsumer(settings.redis_url)
    return NotificationEventConsumer(redis_consumer)


# Background task to run event consumer
async def run_event_consumer():
    """Background task to run event consumer"""
    consumer = get_event_consumer()
    
    try:
        logger.info("Starting notification event consumer")
        await consumer.start()
    except Exception as e:
        logger.error(f"Event consumer error: {e}", exc_info=True)
    finally:
        await consumer.stop()
        logger.info("Event consumer stopped")