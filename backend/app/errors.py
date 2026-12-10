"""
Error types and handlers - SPEC.md section 8.
Every error uses: { error: { code, message, details?, trace_id } }
Codes: unauthorized, forbidden, not_found, validation_failed, rate_limited,
       guard_blocked, upstream_unavailable, internal
"""
from __future__ import annotations
from fastapi import Request, status
from fastapi.responses import JSONResponse


class ResolveAIError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: object = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        super().__init__(message)


class UnauthorizedError(ResolveAIError):
    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__("unauthorized", message, status.HTTP_401_UNAUTHORIZED)


class ForbiddenError(ResolveAIError):
    def __init__(self, message: str = "Access denied") -> None:
        super().__init__("forbidden", message, status.HTTP_403_FORBIDDEN)


class NotFoundError(ResolveAIError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__("not_found", message, status.HTTP_404_NOT_FOUND)


class AppValidationError(ResolveAIError):
    def __init__(self, message: str, details: object = None) -> None:
        super().__init__(
            "validation_failed",
            message,
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            details,
        )


class RateLimitedError(ResolveAIError):
    def __init__(self) -> None:
        super().__init__(
            "rate_limited",
            "Too many requests. Please wait.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        )


class GuardBlockedError(ResolveAIError):
    def __init__(self, message: str = "Message blocked by safety guard") -> None:
        super().__init__("guard_blocked", message, status.HTTP_400_BAD_REQUEST)


class UpstreamUnavailableError(ResolveAIError):
    def __init__(self, system: str = "external system") -> None:
        super().__init__(
            "upstream_unavailable",
            f"Unable to reach {system}. Please try again later.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )


async def resolveai_error_handler(request: Request, exc: ResolveAIError) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "trace_id": trace_id,
            }
        },
    )


async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    trace_id = getattr(request.state, "trace_id", "unknown")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal",
                "message": "An internal error occurred.",
                "trace_id": trace_id,
            }
        },
    )
