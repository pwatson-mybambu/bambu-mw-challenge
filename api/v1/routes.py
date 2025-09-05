from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401  (needed for dependency factory)

from database.connection import get_db_session

from .schemas import (
    Notification as NotificationSchema,
    NotificationCreate,
    NotificationResponse,
    NotificationUpdate,
    PaginatedResponse,
    Template as TemplateSchema,
    TemplateCreate,
    TemplateResponse,
    TemplateUpdate,
    UserPreference as UserPrefSchema,
    UserPreferenceResponse,
    UserPreferenceUpdate,
    NotificationType as APINotificationType,
    NotificationStatus as APINotificationStatus,
)

from core.models import (
    NotificationLog,
    NotificationTemplate,
    UserPreference as UserPrefModel,
    NotificationType as CoreNotificationType,
    NotificationStatus as CoreNotificationStatus,
)
from core.services import NotificationService, UserPreferenceService


"""API v1 routes for notifications, templates, and user preferences."""


# Routers per resource group
notification_router = APIRouter(prefix="/notifications", tags=["Notifications"])
template_router = APIRouter(prefix="/templates", tags=["Templates"])
preference_router = APIRouter(prefix="/preferences", tags=["User Preferences"])


def get_notification_service(
    session: AsyncSession = Depends(get_db_session),
) -> NotificationService:
    """Build NotificationService with injected AsyncSession."""

    return NotificationService(session)


def get_user_pref_service(
    session: AsyncSession = Depends(get_db_session),
) -> UserPreferenceService:
    """Build UserPreferenceService with injected AsyncSession."""

    return UserPreferenceService(session)


# --------- Mapping helpers (SQLAlchemy model -> Pydantic schema) ---------
def _to_api_type(t: CoreNotificationType) -> APINotificationType:
    """Map core enum to API enum by value."""

    return APINotificationType(t.value)


def _to_api_status(s: CoreNotificationStatus) -> APINotificationStatus:
    """Map core enum status to API enum status by value."""

    return APINotificationStatus(s.value)


def _to_core_type(t: APINotificationType) -> CoreNotificationType:
    """Map API enum to core enum by value."""

    return CoreNotificationType(t.value)


def _to_core_status(s: APINotificationStatus) -> CoreNotificationStatus:
    """Map API enum status to core enum status by value."""

    return CoreNotificationStatus(s.value)


def _notification_model_to_schema(n: NotificationLog) -> NotificationSchema:
    """Convert SQLAlchemy NotificationLog model to API schema."""

    return NotificationSchema(
        id=str(n.id),
        user_id=str(n.user_id),
        template_id=str(n.template_id) if n.template_id is not None else "",
        type=_to_api_type(n.type),
        status=_to_api_status(n.status),
        content=n.content,
        created_at=n.created_at,
        sent_at=n.sent_at,
    )


def _template_model_to_schema(t: NotificationTemplate) -> TemplateSchema:
    """Convert SQLAlchemy NotificationTemplate model to API schema."""

    return TemplateSchema(
        id=str(t.id),
        name=t.name,
        subject=t.subject,
        body=t.body,
        type=_to_api_type(t.type),
        variables=t.variables,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def _pref_model_to_schema(p: UserPrefModel) -> UserPrefSchema:
    """Convert SQLAlchemy UserPreference model to API schema."""

    return UserPrefSchema(
        user_id=str(p.user_id),
        email_enabled=bool(p.email_enabled),
        sms_enabled=bool(p.sms_enabled),
        push_enabled=bool(p.push_enabled),
    )


# ===========================
# Notification Management
# ===========================
@notification_router.post(
    "/send",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=NotificationResponse,
)
async def send_notification(
    payload: NotificationCreate,
    svc: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
    """Queue a notification and return its generated identifier.

    Validates user preferences and type; returns 400 if invalid input.
    """
    try:
        user_id = int(payload.user_id)
        template_id = int(payload.template_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="`user_id` and `template_id` must be integers.",
        )

    data = {
        "user_id": user_id,
        "template_id": template_id,
        "type": _to_core_type(payload.type),
        "content": payload.content,
    }

    log = await svc.send_notification(data)

    return NotificationResponse(
        message="Notification queued for delivery",
        notification_id=str(log.id),
    )


@notification_router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=NotificationSchema,
)
async def get_notification(
    id: str = Path(..., description="The ID of the notification to retrieve"),
    svc: NotificationService = Depends(get_notification_service),
) -> NotificationSchema:
    """Retrieve a specific notification by ID.

    Returns:
        NotificationSchema: The notification data.

    Raises:
        HTTPException: 400 if `id` is not int, 404 if not found.
    """
    try:
        notif_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    n = await svc.get_notification(notif_id)
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")

    return _notification_model_to_schema(n)


@notification_router.get(
    "/user/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=PaginatedResponse,
)
async def list_user_notifications(
    user_id: str = Path(..., description="The ID of the user"),
    skip: int = Query(0, ge=0, description="Number of notifications to skip"),
    limit: int = Query(
        10, ge=1, le=100, description="Maximum number of notifications to return"
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse:
    """List notifications for a specific user with pagination."""
    try:
        uid = int(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`user_id` must be an integer.")

    items = await svc.get_user_notifications(uid, skip=skip, limit=limit)
    api_items = [_notification_model_to_schema(n) for n in items]

    return PaginatedResponse(total=len(api_items), items=api_items)


@notification_router.put(
    "/{id}/status",
    status_code=status.HTTP_200_OK,
    response_model=NotificationResponse,
)
async def update_notification_status(
    status_update: NotificationUpdate,
    id: str = Path(..., description="The ID of the notification"),
    svc: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
    """Update a notification status. Returns 404 if not found."""
    try:
        notif_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    updated = await svc.update_notification_status(
        notification_id=notif_id,
        status=_to_core_status(status_update.status),
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Notification not found.")

    return NotificationResponse(
        message="Notification status updated", notification_id=str(notif_id)
    )


# ===========================
# Template Management
# ===========================
@template_router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=PaginatedResponse,
)
async def list_templates(
    skip: int = Query(0, ge=0, description="Number of templates to skip"),
    limit: int = Query(
        10, ge=1, le=100, description="Maximum number of templates to return"
    ),
    svc: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse:
    """List notification templates with pagination."""
    items = await svc.get_all_templates(skip=skip, limit=limit)
    api_items = [_template_model_to_schema(t) for t in items]

    return PaginatedResponse(total=len(api_items), items=api_items)


@template_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TemplateResponse,
)
async def create_template(
    template: TemplateCreate,
    svc: NotificationService = Depends(get_notification_service),
) -> TemplateResponse:
    """Create a new template. Returns 201 with new template ID."""
    data = {
        "name": template.name,
        "subject": template.subject,
        "body": template.body,
        "type": _to_core_type(template.type),
        "variables": template.variables,
    }
    created = await svc.create_template(data)

    return TemplateResponse(message="Template created", template_id=str(created.id))


@template_router.get(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=TemplateSchema,
)
async def get_template(
    id: str = Path(..., description="The ID of the template to retrieve"),
    svc: NotificationService = Depends(get_notification_service),
) -> TemplateSchema:
    """Retrieve a template by ID. Returns 404 if not found."""
    try:
        template_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    t = await svc.get_template(template_id)
    if not t:
        raise HTTPException(status_code=404, detail="Template not found.")

    return _template_model_to_schema(t)


@template_router.put(
    "/{id}",
    status_code=status.HTTP_200_OK,
    response_model=TemplateResponse,
)
async def update_template(
    template: TemplateUpdate,
    id: str = Path(..., description="The ID of the template to update"),
    svc: NotificationService = Depends(get_notification_service),
) -> TemplateResponse:
    """Update an existing template. Returns 404 if template does not exist."""
    try:
        template_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    data = template.dict(exclude_unset=True)
    if "type" in data and data["type"] is not None:
        data["type"] = _to_core_type(data["type"])

    updated = await svc.update_template(template_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Template not found.")

    return TemplateResponse(message="Template updated", template_id=str(template_id))


@template_router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_template(
    id: str = Path(..., description="The ID of the template to delete"),
    svc: NotificationService = Depends(get_notification_service),
) -> Response:
    """Delete a template. Returns 204 on success, 404 if not found."""
    try:
        template_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    deleted = await svc.delete_template(template_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Template not found.")

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ===========================
# User Preferences
# ===========================
@preference_router.get(
    "/user/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=UserPrefSchema,
)
async def get_user_preferences(
    user_id: str = Path(..., description="The ID of the user"),
    svc: UserPreferenceService = Depends(get_user_pref_service),
) -> UserPrefSchema:
    """Get user notification preferences. Returns 404 if not found."""
    try:
        uid = int(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`user_id` must be an integer.")

    prefs = await svc.get_user_preferences(uid)
    if not prefs:
        raise HTTPException(status_code=404, detail="User preferences not found.")

    return _pref_model_to_schema(prefs)


@preference_router.put(
    "/user/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=UserPreferenceResponse,
)
async def update_user_preferences(
    preference_update: UserPreferenceUpdate,
    user_id: str = Path(..., description="The ID of the user"),
    svc: UserPreferenceService = Depends(get_user_pref_service),
) -> UserPreferenceResponse:
    """Create or update user notification preferences. Returns 200 with a success message."""
    try:
        uid = int(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`user_id` must be an integer.")

    data = preference_update.dict(exclude_unset=True)
    await svc.update_user_preferences(uid, data)

    return UserPreferenceResponse(message="User preferences updated", user_id=str(uid))
