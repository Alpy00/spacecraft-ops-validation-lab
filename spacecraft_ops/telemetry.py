"""A packet and the last-known telemetry at a mission-clock instant."""

from dataclasses import dataclass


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
