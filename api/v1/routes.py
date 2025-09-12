from __future__ import annotations

import asyncio
import logging
import random
import uuid
from typing import Dict, Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401
from sqlalchemy.exc import IntegrityError

from infra.database.connection import get_db_session
import infra.telemetry as telemetry
import core.exceptions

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


notification_router = APIRouter(prefix="/notifications", tags=["Notifications"])
template_router = APIRouter(prefix="/templates", tags=["Templates"])
preference_router = APIRouter(prefix="/preferences", tags=["User Preferences"])
dev_router = APIRouter(prefix="/dev", tags=["Development Utilities"])


def get_notification_service(
    session: AsyncSession = Depends(get_db_session),
) -> NotificationService:
    return NotificationService(session)


def get_user_pref_service(
    session: AsyncSession = Depends(get_db_session),
) -> UserPreferenceService:
    return UserPreferenceService(session)


def _to_api_type(t: CoreNotificationType) -> APINotificationType:
    return APINotificationType(t.value)


def _to_api_status(s: CoreNotificationStatus) -> APINotificationStatus:
    return APINotificationStatus(s.value)


def _to_core_type(t: APINotificationType) -> CoreNotificationType:
    return CoreNotificationType(t.value)


def _to_core_status(s: APINotificationStatus) -> CoreNotificationStatus:
    return CoreNotificationStatus(s.value)


def _notification_model_to_schema(n: NotificationLog) -> NotificationSchema:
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
    return UserPrefSchema(
        user_id=str(p.user_id),
        email_enabled=bool(p.email_enabled),
        sms_enabled=bool(p.sms_enabled),
        push_enabled=bool(p.push_enabled),
    )


@notification_router.post(
    "/send",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=NotificationResponse,
)
async def send_notification(
    payload: NotificationCreate,
    svc: NotificationService = Depends(get_notification_service),
) -> NotificationResponse:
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

    # Tests expect track_send to be used on this endpoint
    with telemetry.track_send(payload.type.value):
        try:
            log = await svc.send_notification(data)

        except HTTPException as http_exc:
            raise http_exc

        except core.exceptions.ProviderTimeoutError as e:
            logger.warning(
                f"Provider timeout: {e}",
                extra={"user_id": user_id, "template_id": template_id, "type": payload.type.value}
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Notification provider timeout, please try again later"
            )

        except core.exceptions.InvalidTemplateError as e:
            logger.error("Invalid template: %s", e, extra={"template_id": template_id})
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Template {template_id} is invalid"
            )

        except core.exceptions.UserPreferenceError as e:
            logger.error("User preference error: %s", e, extra={"user_id": user_id})
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

        except core.exceptions.AdapterError as e:
            logger.error(
                "Adapter error: %s", e,
                extra={"user_id": user_id, "type": payload.type.value}
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Notification provider error, please try again later"
            )

        except Exception as e:
            logger.exception(
                "Unexpected error in notification service",
                extra={"user_id": user_id, "template_id": template_id, "type": payload.type.value}
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to send notification"
            )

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
    limit: int = Query(10, ge=1, le=100, description="Maximum number of notifications to return"),
    svc: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse:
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

    return NotificationResponse(message="Notification status updated", notification_id=str(notif_id))


@template_router.get(
    "",
    status_code=status.HTTP_200_OK,
    response_model=PaginatedResponse,
)
async def list_templates(
    skip: int = Query(0, ge=0, description="Number of templates to skip"),
    limit: int = Query(10, ge=1, le=100, description="Maximum number of templates to return"),
    svc: NotificationService = Depends(get_notification_service),
) -> PaginatedResponse:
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
    data = {
        "name": template.name,
        "subject": template.subject,
        "body": template.body,
        "type": _to_core_type(template.type),
        "variables": template.variables,
    }
    try:
        created = await svc.create_template(data)
        await svc.session.commit()
    except IntegrityError:
        await svc.session.rollback()
        raise HTTPException(status_code=500, detail="Duplicate template name")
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

    await svc.session.commit()
    return TemplateResponse(message="Template updated", template_id=str(template_id))


@template_router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_template(
    id: str = Path(..., description="The ID of the template to delete"),
    svc: NotificationService = Depends(get_notification_service),
) -> Response:
    try:
        template_id = int(id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`id` must be an integer.")

    deleted = await svc.delete_template(template_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Template not found.")

    await svc.session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# User Preference endpoints
@preference_router.get(
    "/user/{user_id}",
    status_code=status.HTTP_200_OK,
    response_model=UserPrefSchema,
)
async def get_user_preferences(
    user_id: str = Path(..., description="The ID of the user"),
    svc: UserPreferenceService = Depends(get_user_pref_service),
) -> UserPrefSchema:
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
    preferences: UserPreferenceUpdate,
    user_id: str = Path(..., description="The ID of the user"),
    svc: UserPreferenceService = Depends(get_user_pref_service),
) -> UserPreferenceResponse:
    try:
        uid = int(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="`user_id` must be an integer.")

    data = preferences.dict(exclude_unset=True)
    updated = await svc.update_user_preferences(uid, data)
    await svc.session.commit()

    return UserPreferenceResponse(
        message="User preferences updated",
        user_id=str(uid),
    )


logger = logging.getLogger(__name__)


@dev_router.post(
    "/simulate-flow",
    status_code=status.HTTP_200_OK,
)
async def simulate_flow(
    channel: str = Query("email", description="Channel to use: email, sms, or push"),
    mode: str = Query("success", description="Mode: success, random_failure, or timeout"),
    user_id: Optional[int] = Query(None, description="User ID (defaults to 1 if not provided)"),
    notif_svc: NotificationService = Depends(get_notification_service),
    pref_svc: UserPreferenceService = Depends(get_user_pref_service),
) -> Dict[str, Any]:
    if channel not in ["email", "sms", "push"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Channel must be one of: email, sms, push",
        )
    if mode not in ["success", "random_failure", "timeout"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mode must be one of: success, random_failure, timeout",
        )

    uid = user_id if user_id is not None else 1

    # Ensure a demo template exists
    template_name = "demo_welcome"
    template = await notif_svc.template_repo.get_by_name(template_name)
    if not template:
        template = await notif_svc.create_template({
            "name": template_name,
            "subject": "Welcome to the Notification Service",
            "body": "Hello {{name}}, welcome to our service!",
            "type": CoreNotificationType(channel),
            "variables": {"name": "string"},
        })
        await notif_svc.session.commit()

    # Ensure the user has a prefs row so the demo works
    prefs = await pref_svc.get_user_preferences(uid)
    if not prefs:
        await pref_svc.update_user_preferences(uid, {
            "email_enabled": True,
            "sms_enabled": True,
            "push_enabled": True,
        })
        await pref_svc.session.commit()

    notification_data = {
        "user_id": uid,
        "template_id": template.id,
        "type": CoreNotificationType(channel),
        "content": f"This is a simulated {channel} notification in {mode} mode.",
    }

    event_id = str(uuid.uuid4())

    try:
        if mode == "random_failure" and random.random() < 0.5:
            raise Exception("Simulated random failure")

        if mode == "timeout":
            await asyncio.sleep(2)
            raise TimeoutError("Simulated provider timeout")

        log = await notif_svc.send_notification(notification_data)

        return {
            "status": "ok",
            "log_id": log.id,
            "event_id": event_id,
            "mode": mode,
            "channel": channel,
            "user_id": uid,
            "template_id": template.id,
            "message": f"Successfully simulated {channel} notification flow",
        }

    except Exception as exc:
        telemetry.record_send_result(channel, "failed")
        return {
            "status": "error",
            "event_id": event_id,
            "mode": mode,
            "channel": channel,
            "user_id": uid,
            "template_id": template.id,
            "error": str(exc),
            "message": f"Simulated {channel} notification failure (as requested)",
        }