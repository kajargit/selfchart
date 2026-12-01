from typing import Any

from fastapi import HTTPException


def error_detail(code: str, **params: Any) -> dict[str, Any]:
    return {"code": code, "params": params}


def http_error(status_code: int, code: str, **params: Any) -> HTTPException:
    return HTTPException(status_code=status_code, detail=error_detail(code, **params))
