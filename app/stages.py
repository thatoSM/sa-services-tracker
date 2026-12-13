"""The stages an incident moves through. Stages only move forward."""

from enum import IntEnum


class Stage(IntEnum):
    """Ordered stages. A higher number means further along.

    They follow the steps a utility's own repair updates go through:
    the problem is reported, the utility logs it, finds the fault, sends technicians, restores it.
    """

    REPORTED = 1
    LOGGED = 2
    FAULT_FINDING = 3
    TECHNICIANS_FIXING = 4
    RESTORED = 5


class StageError(Exception):
    """Raised when a stage change is not allowed."""


def stage_label(stage: Stage | int) -> str:
    """The stage in plain words, for example "technicians fixing"."""
    return Stage(stage).name.lower().replace("_", " ")
