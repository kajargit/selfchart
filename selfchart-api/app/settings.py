from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import api_keys
from app.api_keys import PROVIDERS, CheckableProvider, Provider, stored_api_key
from app.auth import CurrentUserDep, require_password
from app.db import Db
from app.errors import http_error
from app.instructions import INSTRUCTIONS_MAX_LENGTH, default_instructions, effective_instructions
from app.models import ApiKey, SettingsAuditEntry, User

AUDIT_DEFAULT_ENTRIES = 50
AUDIT_MAX_ENTRIES = 200

router = APIRouter(prefix="/api/settings", tags=["settings"])


class ApiKeyStatus(BaseModel):
    provider: Provider
    configured: bool
    last4: str | None
    updated_at: datetime | None


class ApiKeyUpdate(BaseModel):
    api_key: str = Field(min_length=1, max_length=500, pattern=r"^\S+$")
    password: str | None = None


class AssistantInstructions(BaseModel):
    instructions: str
    is_default: bool
    default: str


class AssistantInstructionsUpdate(BaseModel):
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=INSTRUCTIONS_MAX_LENGTH)]


class SettingsAuditView(BaseModel):
    id: int
    created_at: datetime
    event: str
    details: dict[str, Any]


def last4(api_key: str) -> str:
    return api_key[-4:]


def status(provider: str, entry: ApiKey | None) -> ApiKeyStatus:
    if entry is None:
        return ApiKeyStatus(provider=provider, configured=False, last4=None, updated_at=None)
    return ApiKeyStatus(provider=provider, configured=True, last4=last4(entry.api_key), updated_at=entry.updated_at)


def write_settings_audit(db: AsyncSession, user: User, event: str, details: dict[str, Any]) -> None:
    db.add(SettingsAuditEntry(user_id=user.id, event=event, details=details))


@router.get("/api-keys")
async def get_api_keys(user: CurrentUserDep, db: Db) -> list[ApiKeyStatus]:
    return [status(provider, await stored_api_key(db, user.id, provider)) for provider in PROVIDERS]


@router.put("/api-keys/{provider}")
async def update_api_key(provider: Provider, body: ApiKeyUpdate, user: CurrentUserDep, db: Db) -> ApiKeyStatus:
    require_password(user, body.password, "password_required_api_key")
    entry = await stored_api_key(db, user.id, provider)
    if entry is not None and entry.api_key == body.api_key:
        return status(provider, entry)
    old_last4 = last4(entry.api_key) if entry else None
    if entry is None:
        entry = ApiKey(user_id=user.id, provider=provider, api_key=body.api_key)
        db.add(entry)
    else:
        entry.api_key = body.api_key
    write_settings_audit(
        db, user, "api_key_changed", {"provider": provider, "old_last4": old_last4, "new_last4": last4(body.api_key)}
    )
    await db.commit()
    await db.refresh(entry)
    return status(provider, entry)


@router.post("/api-keys/{provider}/check", status_code=204)
async def check_api_key(provider: CheckableProvider, user: CurrentUserDep, db: Db) -> Response:
    entry = await stored_api_key(db, user.id, provider)
    if entry is None:
        raise http_error(404, "api_key_missing", provider=provider)
    try:
        await api_keys.check_key(provider, entry.api_key)
    except api_keys.ApiKeyRejected:
        raise http_error(422, "api_key_invalid", provider=provider)
    except api_keys.ProviderUnreachable:
        raise http_error(503, "provider_unreachable", provider=provider)
    return Response(status_code=204)


def instructions_view(user: User) -> AssistantInstructions:
    return AssistantInstructions(
        instructions=effective_instructions(user),
        is_default=user.assistant_instructions is None,
        default=default_instructions(user),
    )


async def store_instructions(db: AsyncSession, user: User, instructions: str | None) -> AssistantInstructions:
    if instructions == default_instructions(user):
        instructions = None
    if instructions != user.assistant_instructions:
        user.assistant_instructions = instructions
        write_settings_audit(db, user, "assistant_instructions_changed", {"is_default": instructions is None})
        await db.commit()
    return instructions_view(user)


@router.get("/assistant-instructions")
async def get_assistant_instructions(user: CurrentUserDep) -> AssistantInstructions:
    return instructions_view(user)


@router.put("/assistant-instructions")
async def update_assistant_instructions(
    body: AssistantInstructionsUpdate, user: CurrentUserDep, db: Db
) -> AssistantInstructions:
    return await store_instructions(db, user, body.instructions)


@router.delete("/assistant-instructions")
async def reset_assistant_instructions(user: CurrentUserDep, db: Db) -> AssistantInstructions:
    return await store_instructions(db, user, None)


@router.get("/audit")
async def get_settings_audit(
    user: CurrentUserDep,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=AUDIT_MAX_ENTRIES)] = AUDIT_DEFAULT_ENTRIES,
) -> list[SettingsAuditView]:
    entries = await db.scalars(
        select(SettingsAuditEntry)
        .where(SettingsAuditEntry.user_id == user.id)
        .order_by(SettingsAuditEntry.created_at.desc(), SettingsAuditEntry.id.desc())
        .limit(limit)
    )
    return [SettingsAuditView(id=e.id, created_at=e.created_at, event=e.event, details=e.details) for e in entries]
