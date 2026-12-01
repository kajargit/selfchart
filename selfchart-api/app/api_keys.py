from functools import lru_cache
from typing import Annotated, Literal, get_args

import anthropic
from anthropic import AsyncAnthropic
from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import garmin
from app.auth import CurrentUserDep
from app.db import Db
from app.errors import http_error
from app.models import ApiKey

Provider = Literal["anthropic", "garmin"]
CheckableProvider = Literal["anthropic", "garmin"]
PROVIDERS: tuple[str, ...] = get_args(Provider)
CHECK_TIMEOUT_SECONDS = 10
CLIENT_CACHE_SIZE = 8


class ApiKeyRejected(Exception):
    pass


class ProviderUnreachable(Exception):
    pass


async def stored_api_key(db: AsyncSession, user_id: int, provider: str) -> ApiKey | None:
    return await db.scalar(select(ApiKey).where(ApiKey.user_id == user_id, ApiKey.provider == provider))


async def required_api_key(db: AsyncSession, user_id: int, provider: str) -> str:
    entry = await stored_api_key(db, user_id, provider)
    if entry is None:
        raise http_error(409, "api_key_missing", provider=provider)
    return entry.api_key


@lru_cache(maxsize=CLIENT_CACHE_SIZE)
def cached_anthropic_client(api_key: str) -> AsyncAnthropic:
    return AsyncAnthropic(api_key=api_key)


async def anthropic_client(user: CurrentUserDep, db: Db) -> AsyncAnthropic:
    return cached_anthropic_client(await required_api_key(db, user.id, "anthropic"))


AnthropicClient = Annotated[AsyncAnthropic, Depends(anthropic_client)]


async def check_anthropic(api_key: str) -> None:
    client = AsyncAnthropic(api_key=api_key, timeout=CHECK_TIMEOUT_SECONDS, max_retries=0)
    try:
        await client.models.list(limit=1)
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
        raise ApiKeyRejected() from error
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise ProviderUnreachable() from error
    finally:
        await client.close()


async def check_garmin(api_key: str) -> None:
    async with garmin.http_client() as http:
        try:
            await garmin.fetch_token(http, api_key)
        except garmin.GarminKeyRejected as error:
            raise ApiKeyRejected() from error
        except (garmin.GarminUnreachable, garmin.GarminUnexpectedResponse) as error:
            raise ProviderUnreachable() from error


CHECKS = {"anthropic": check_anthropic, "garmin": check_garmin}


async def check_key(provider: str, api_key: str) -> None:
    await CHECKS[provider](api_key)
