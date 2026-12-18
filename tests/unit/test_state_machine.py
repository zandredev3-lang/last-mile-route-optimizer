"""Unit tests for the strict parcel lifecycle state machine."""

from __future__ import annotations

import pytest

from last_mile.domain.enums import ParcelStatus
from last_mile.domain.exceptions import InvalidStateTransitionError
from last_mile.domain.state_machine import (
    allowed_next_states,
    can_transition,
    is_terminal_status,
    validate_transition,
)


@pytest.mark.parametrize(
    "terminal_target",
    [ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT],
)
def test_happy_path_lifecycle_succeeds(terminal_target: ParcelStatus) -> None:
    path = [
        (ParcelStatus.MANIFESTED, ParcelStatus.SORTED),
        (ParcelStatus.SORTED, ParcelStatus.OUT_FOR_DELIVERY),
        (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.NEXT_STOP),
        (ParcelStatus.NEXT_STOP, terminal_target),
    ]
    for current, target in path:
        assert can_transition(current, target) is True
        assert validate_transition(current, target, parcel_id="P-100") == target


@pytest.mark.parametrize(
    ("current", "illegal_target"),
    [
        (ParcelStatus.MANIFESTED, ParcelStatus.DELIVERED),
        (ParcelStatus.MANIFESTED, ParcelStatus.OUT_FOR_DELIVERY),
        (ParcelStatus.MANIFESTED, ParcelStatus.NEXT_STOP),
        (ParcelStatus.MANIFESTED, ParcelStatus.FAILED_ATTEMPT),
        (ParcelStatus.SORTED, ParcelStatus.NEXT_STOP),
        (ParcelStatus.SORTED, ParcelStatus.DELIVERED),
        (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED),
        (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.FAILED_ATTEMPT),
        (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.SORTED),
        (ParcelStatus.NEXT_STOP, ParcelStatus.OUT_FOR_DELIVERY),
        # Terminal states cannot mutate
        (ParcelStatus.DELIVERED, ParcelStatus.SORTED),
        (ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT),
        (ParcelStatus.DELIVERED, ParcelStatus.DELIVERED),
        (ParcelStatus.FAILED_ATTEMPT, ParcelStatus.DELIVERED),
        (ParcelStatus.FAILED_ATTEMPT, ParcelStatus.NEXT_STOP),
        (ParcelStatus.FAILED_ATTEMPT, ParcelStatus.FAILED_ATTEMPT),
        # Self-transitions are disallowed
        (ParcelStatus.MANIFESTED, ParcelStatus.MANIFESTED),
        (ParcelStatus.SORTED, ParcelStatus.SORTED),
        (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.OUT_FOR_DELIVERY),
        (ParcelStatus.NEXT_STOP, ParcelStatus.NEXT_STOP),
    ],
)
def test_illegal_transitions_raise_explicit_error(
    current: ParcelStatus,
    illegal_target: ParcelStatus,
) -> None:
    assert can_transition(current, illegal_target) is False
    with pytest.raises(InvalidStateTransitionError) as exc_info:
        validate_transition(current, illegal_target, parcel_id="P-999")

    assert exc_info.value.current_status == current
    assert exc_info.value.target_status == illegal_target
    assert exc_info.value.parcel_id == "P-999"


def test_terminal_states_and_allowed_next_states() -> None:
    assert is_terminal_status(ParcelStatus.DELIVERED) is True
    assert is_terminal_status(ParcelStatus.FAILED_ATTEMPT) is True
    assert is_terminal_status(ParcelStatus.NEXT_STOP) is False
    assert allowed_next_states(ParcelStatus.DELIVERED) == frozenset()
    assert allowed_next_states(ParcelStatus.NEXT_STOP) == frozenset(
        {ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT}
    )
