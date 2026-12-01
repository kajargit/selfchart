from functools import lru_cache
from typing import Annotated

from pydantic import BeforeValidator, DirectoryPath, StringConstraints
from pydantic_settings import BaseSettings

STRICT_BOOLEANS = ("true", "false")


def strict_boolean(value: object) -> object:
    if isinstance(value, str) and value not in STRICT_BOOLEANS:
        raise ValueError(f"must be one of: {', '.join(STRICT_BOOLEANS)}")
    return value


class Settings(BaseSettings):
    database_url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    session_cookie_secure: Annotated[bool, BeforeValidator(strict_boolean)]
    files_dir: DirectoryPath


@lru_cache
def get_settings() -> Settings:
    return Settings()
