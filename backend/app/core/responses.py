"""The JSON envelope shared by every API response."""

from typing import Literal

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.core.logging import request_id_var


class SuccessResponse[T](BaseModel):
    success: Literal[True] = True
    data: T
    request_id: str | None = Field(default_factory=request_id_var.get)


class ErrorDetail(BaseModel):
    field: str
    message: str


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []


class ErrorResponse(BaseModel):
    success: Literal[False] = False
    error: ErrorInfo
    request_id: str | None = Field(default_factory=request_id_var.get)


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    details: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error=ErrorInfo(code=code, message=message, details=details or []))
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)
