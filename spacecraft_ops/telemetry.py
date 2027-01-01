"""A packet, the last-known telemetry at a mission-clock instant and the accepted number formats."""

import re
from dataclasses import dataclass


# Python alone would also accept 1_0, other digit characters and nan.
INTEGER = re.compile(r"[+-]?(0|[1-9][0-9]*)")
REAL = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")


def exact(value: float) -> str:
    """Print every digit, so that 69.9999999 is never shown as 70."""
    return repr(float(value)).removesuffix(".0")


@dataclass(frozen=True)
class Sample:
    time_s: int
    parameter: str
    value: float


@dataclass(frozen=True)
class ClockReading:
    time_s: int
    last_sample: Sample | None
    max_age_s: int
    alarm_open: bool

    @property
    def age_s(self) -> int | None:
        if self.last_sample is None:
            return None
        return self.time_s - self.last_sample.time_s

    @property
    def freshness(self) -> str:
        age = self.age_s
        if age is None:
            return "NO_DATA"
        return "FRESH" if age <= self.max_age_s else "STALE"
