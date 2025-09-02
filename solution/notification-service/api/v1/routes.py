"""
FastAPI routes for the notification service API v1.
Implements RESTful endpoints with proper HTTP semantics.
"""
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Depends, Query, status

from core.models import (
    NotificationRequest,
    NotificationStatus,
    NotificationType
)
from core.services import NotificationService
from api.v1.schemas import (
    SendNotificationRequest,
    SendNotificationResponse,
    NotificationStatusResponse,
    UserNotificationsResponse,
    CreateTemplateRequest,
    TemplateResponse,
    UpdateTemplateRequest,
    UserPreferencesResponse,
    UpdateUserPreferencesRequest,
    HealthResponse
)
from utils.dependencies import (
    get_notification_service,
    get_current_user_context
)


router = APIRouter(prefix="/api/v1")


# Health check endpoints
@router.get("/health/live", response_model=HealthResponse, tags=["health"])
async def health_live():
    """Liveness probe - is the service running?"""
    return HealthResponse(status="ok", message="Service is running")


@router.get("/health/ready", response_model=HealthResponse, tags=["health"])
async def health_ready(
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Readiness probe - is the service ready to accept requests?"""
    # Could add database connectivity checks here
    return HealthResponse(status="ok", message="Service is ready")


# Notification endpoints
@router.post(
    "/notifications/send",
    response_model=SendNotificationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a notification",
    description="Send a notification to a user based on a template",
    tags=["notifications"]
)
async def send_notification(
    request: SendNotificationRequest,
    notification_service: NotificationService = Depends(get_notification_service),
    user_context = Depends(get_current_user_context)
):
    """Send a notification asynchronously"""
    try:
        notification_request = NotificationRequest(
            user_id=request.user_id,
            template_name=request.template_name,
            context=request.context,
            priority=request.priority,
            scheduled_at=request.scheduled_at
        )
        
        response = await notification_service.send_notification(
            notification_request
        )
        
        return SendNotificationResponse(
            id=response.id,
            status=response.status.value,
            message=response.message
        )
        
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get(
    "/notifications/{notification_id}",
    response_model=NotificationStatusResponse,
    summary="Get notification status",
    description="Get the current status of a notification by ID",
    tags=["notifications"]
)
async def get_notification_status(
    notification_id: int,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Get notification status by ID"""
    notification = await notification_service.get_notification_status(notification_id)
    
    if not notification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found"
        )
    
    return NotificationStatusResponse(
        id=notification.id,
        user_id=notification.user_id,
        template_id=notification.template_id,
        type=notification.type.value,
        status=notification.status.value,
        sent_at=notification.sent_at,
        error_message=notification.error_message,
        data=notification.data,
        created_at=notification.created_at
    )


@router.get(
    "/notifications/user/{user_id}",
    response_model=UserNotificationsResponse,
    summary="Get user notifications",
    description="Get paginated list of notifications for a specific user",
    tags=["notifications"]
)
async def get_user_notifications(
    user_id: int,
    limit: int = Query(50, ge=1, le=100, description="Number of notifications to return"),
    offset: int = Query(0, ge=0, description="Number of notifications to skip"),
    status: Optional[str] = Query(None, description="Filter by status"),
    type: Optional[str] = Query(None, description="Filter by notification type"),
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Get user's notification history with filtering and pagination"""
    try:
        # Note: Status and type filters are available as query params but not implemented yet
        notifications = await notification_service.get_user_notifications(
            user_id=user_id,
            limit=limit,
            offset=offset
        )
        
        return UserNotificationsResponse(
            notifications=[
                NotificationStatusResponse(
                    id=n.id,
                    user_id=n.user_id,
                    template_id=n.template_id,
                    type=n.type.value,
                    status=n.status.value,
                    sent_at=n.sent_at,
                    error_message=n.error_message,
                    data=n.data,
                    created_at=n.created_at
                ) for n in notifications
            ],
            total=len(notifications),
            limit=limit,
            offset=offset
        )
        
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid filter value: {str(e)}"
        )


@router.put(
    "/notifications/{notification_id}/status",
    response_model=NotificationStatusResponse,
    summary="Update notification status",
    description="Update the status of a notification (admin endpoint)",
    tags=["notifications"]
)
async def update_notification_status(
    notification_id: int,
    status: str,
    error_message: Optional[str] = None,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Update notification status (for admin/system use)"""
    try:
        status_enum = NotificationStatus(status)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status: {status}"
        )
    
    # This would typically require admin permissions
    # Implementation would call repository directly
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Status updates not implemented in this demo"
    )


# Template management endpoints
@router.get(
    "/templates",
    response_model=List[TemplateResponse],
    summary="List all templates",
    description="Get paginated list of all notification templates",
    tags=["templates"]
)
async def list_templates(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    notification_service: NotificationService = Depends(get_notification_service)
):
    """List all notification templates"""
    templates = await notification_service.list_templates(limit=limit, offset=offset)
    
    return [
        TemplateResponse(
            id=t.id,
            name=t.name,
            subject=t.subject,
            body=t.body,
            type=t.type.value,
            variables=t.variables,
            created_at=t.created_at,
            updated_at=t.updated_at
        ) for t in templates
    ]


@router.post(
    "/templates",
    response_model=TemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create new template",
    description="Create a new notification template",
    tags=["templates"]
)
async def create_template(
    request: CreateTemplateRequest,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Create a new notification template"""
    try:
        template_data = {
            "name": request.name,
            "subject": request.subject,
            "body": request.body,
            "type": request.type,
            "variables": request.variables
        }
        
        template = await notification_service.create_template(template_data)
        
        return TemplateResponse(
            id=template.id,
            name=template.name,
            subject=template.subject,
            body=template.body,
            type=template.type.value,
            variables=template.variables,
            created_at=template.created_at,
            updated_at=template.updated_at
        )
        
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get(
    "/templates/{template_id}",
    response_model=TemplateResponse,
    summary="Get template details",
    description="Get details of a specific template by ID",
    tags=["templates"]
)
async def get_template(
    template_id: int,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Get template by ID"""
    template = await notification_service.get_template(template_id)
    
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )
    
    return TemplateResponse(
        id=template.id,
        name=template.name,
        subject=template.subject,
        body=template.body,
        type=template.type.value,
        variables=template.variables,
        created_at=template.created_at,
        updated_at=template.updated_at
    )


@router.put(
    "/templates/{template_id}",
    response_model=TemplateResponse,
    summary="Update template",
    description="Update an existing template",
    tags=["templates"]
)
async def update_template(
    template_id: int,
    request: UpdateTemplateRequest,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Update existing template"""
    update_data = request.model_dump(exclude_unset=True)
    
    template = await notification_service.update_template(template_id, update_data)
    
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )
    
    return TemplateResponse(
        id=template.id,
        name=template.name,
        subject=template.subject,
        body=template.body,
        type=template.type.value,
        variables=template.variables,
        created_at=template.created_at,
        updated_at=template.updated_at
    )


@router.delete(
    "/templates/{template_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete template",
    description="Delete a template by ID",
    tags=["templates"]
)
async def delete_template(
    template_id: int,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Delete template by ID"""
    deleted = await notification_service.delete_template(template_id)
    
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )


# User preferences endpoints
@router.get(
    "/preferences/user/{user_id}",
    response_model=UserPreferencesResponse,
    summary="Get user preferences",
    description="Get notification preferences for a specific user",
    tags=["preferences"]
)
async def get_user_preferences(
    user_id: int,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Get user notification preferences"""
    preferences = await notification_service.get_user_preferences(user_id)
    
    if not preferences:
        # Create default preferences if they don't exist
        preferences = await notification_service.update_user_preferences(user_id, {})
    
    return UserPreferencesResponse(
        id=preferences.id,
        user_id=preferences.user_id,
        email_enabled=preferences.email_enabled,
        sms_enabled=preferences.sms_enabled,
        push_enabled=preferences.push_enabled,
        quiet_hours_start=preferences.quiet_hours_start,
        quiet_hours_end=preferences.quiet_hours_end,
        max_emails_per_day=preferences.max_emails_per_day,
        max_sms_per_day=preferences.max_sms_per_day,
        updated_at=preferences.updated_at
    )


@router.put(
    "/preferences/user/{user_id}",
    response_model=UserPreferencesResponse,
    summary="Update user preferences",
    description="Update notification preferences for a specific user",
    tags=["preferences"]
)
async def update_user_preferences(
    user_id: int,
    request: UpdateUserPreferencesRequest,
    notification_service: NotificationService = Depends(get_notification_service)
):
    """Update user notification preferences"""
    update_data = request.model_dump(exclude_unset=True)
    
    preferences = await notification_service.update_user_preferences(user_id, update_data)
    
    if not preferences:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User preferences not found"
        )
    
    return UserPreferencesResponse(
        id=preferences.id,
        user_id=preferences.user_id,
        email_enabled=preferences.email_enabled,
        sms_enabled=preferences.sms_enabled,
        push_enabled=preferences.push_enabled,
        quiet_hours_start=preferences.quiet_hours_start,
        quiet_hours_end=preferences.quiet_hours_end,
        max_emails_per_day=preferences.max_emails_per_day,
        max_sms_per_day=preferences.max_sms_per_day,
        updated_at=preferences.updated_at
    )