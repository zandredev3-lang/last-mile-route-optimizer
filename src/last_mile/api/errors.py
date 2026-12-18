"""Domain exception to HTTP status code mapping for FastAPI."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from last_mile.domain.exceptions import (
    DomainValidationError,
    EntityNotFoundError,
    InvalidStateTransitionError,
    QrVerificationError,
    ReviewNotAllowedError,
)


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON error handlers for all domain exceptions."""

    @app.exception_handler(InvalidStateTransitionError)
    def handle_invalid_transition(
        request: Request,
        exc: InvalidStateTransitionError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error_code": "INVALID_STATE_TRANSITION",
                "detail": str(exc),
            },
        )

    @app.exception_handler(QrVerificationError)
    def handle_qr_verification_error(
        request: Request,
        exc: QrVerificationError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error_code": "QR_VERIFICATION_FAILED",
                "detail": str(exc),
            },
        )

    @app.exception_handler(ReviewNotAllowedError)
    def handle_review_not_allowed(
        request: Request,
        exc: ReviewNotAllowedError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error_code": "REVIEW_NOT_ALLOWED",
                "detail": str(exc),
            },
        )

    @app.exception_handler(EntityNotFoundError)
    def handle_not_found(
        request: Request,
        exc: EntityNotFoundError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "error_code": "ENTITY_NOT_FOUND",
                "detail": str(exc),
            },
        )

    @app.exception_handler(DomainValidationError)
    def handle_domain_validation(
        request: Request,
        exc: DomainValidationError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error_code": "DOMAIN_VALIDATION_ERROR",
                "detail": str(exc),
            },
        )
