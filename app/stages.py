"""The stages an incident moves through. Stages only move forward."""

from enum import IntEnum


class Stage(IntEnum):
    """Ordered stages. A higher number means further along."""

    REPORTED = 1
    CONFIRMED = 2
    FIXING = 3
    RESOLVED = 4


class StageError(Exception):
    """Raised when a stage change is not allowed."""
