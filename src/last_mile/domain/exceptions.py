"""Explicit domain exceptions for invariant, validation, and state errors."""

from __future__ import annotations

from last_mile.domain.enums import ParcelStatus


class DomainError(Exception):
    """Base exception for all domain rule violations."""


class DomainValidationError(DomainError):
    """Raised when domain inputs violate geometric, temporal, or invariant bounds."""


class EntityNotFoundError(DomainError):
    """Raised when a requested domain aggregate or entity cannot be found."""

    def __init__(self, entity_type: str, identifier: str) -> None:
        self.entity_type = entity_type
        self.identifier = identifier
        super().__init__(f"{entity_type} '{identifier}' was not found.")


class InvalidStateTransitionError(DomainError):
    """Raised when a parcel state transition violates the lifecycle state machine."""

    def __init__(
        self,
        current_status: ParcelStatus,
        target_status: ParcelStatus,
        parcel_id: str | None = None,
    ) -> None:
        self.current_status = current_status
        self.target_status = target_status
        self.parcel_id = parcel_id
        prefix = f"Parcel '{parcel_id}': " if parcel_id is not None else ""
        super().__init__(
            f"{prefix}Illegal state transition from '{current_status.value}' "
            f"to '{target_status.value}'."
        )


class QrVerificationError(DomainError):
    """Raised when a scanned QR code fails package-recipient verification."""

    def __init__(self, parcel_id: str, detail: str | None = None) -> None:
        self.parcel_id = parcel_id
        message = detail or (
            f"Scanned QR code does not match parcel '{parcel_id}'. "
            "Verify you are handing over the correct package."
        )
        super().__init__(message)


class ReviewNotAllowedError(DomainError):
    """Raised when a delivery review is submitted before delivery or duplicated."""
