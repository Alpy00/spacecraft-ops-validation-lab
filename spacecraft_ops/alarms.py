"""Evaluate one temperature channel using mission elapsed time in seconds."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import isfinite

from .telemetry import ClockReading, Sample


@dataclass(frozen=True)
class TemperatureRule:
    parameter: str
    unit: str
    high_limit: float
    persistence_s: int

    def __post_init__(self) -> None:
        if not isinstance(self.unit, str) or not self.unit.strip():
            raise ValueError("unit must name the engineering unit")
        if type(self.high_limit) not in (int, float) or not isfinite(self.high_limit):
            raise ValueError("high_limit must be a finite number")
        if type(self.persistence_s) is not int or self.persistence_s <= 0:
            raise ValueError("persistence_s must be a positive integer in seconds")


@dataclass(frozen=True)
class Observation:
    sample: Sample
    high_elapsed_s: int | None
    timer_reset: bool = False
    alarm_cleared: bool = False
    alarm_opened: bool = False
    alarm_open: bool = False


class TemperatureMonitor:
    """Clock ticks observe the last packet. Only accepted packets update the alarm."""

    def __init__(self, rule: TemperatureRule, max_age_s: int | None = None):
        if max_age_s is not None and (type(max_age_s) is not int or max_age_s < 0):
            raise ValueError("max_age_s must be a nonnegative integer in seconds")
        self.rule = rule
        self.max_age_s = max_age_s
        self._time_s = -1
        self._last_sample: Sample | None = None
        self._first_high_s: int | None = None
        self._alarm_open = False

    def _advance_clock(self, time_s: int) -> None:
        if type(time_s) is not int or time_s < 0 or time_s < self._time_s:
            raise ValueError("Mission time must be nonnegative integer seconds and cannot go backwards")
        self._time_s = time_s

    def advance_to(self, time_s: int) -> ClockReading:
        if self.max_age_s is None:
            raise ValueError(f"Clock checks require parameters.{self.rule.parameter}.max_age_s")
        self._advance_clock(time_s)
        return ClockReading(time_s, self._last_sample, self.max_age_s, self._alarm_open)

    def receive(self, sample: Sample) -> Observation:
        if sample.parameter != self.rule.parameter:
            raise ValueError(
                f"Expected {self.rule.parameter}, received {sample.parameter} at {sample.time_s} s"
            )
        if not isfinite(sample.value):
            raise ValueError(f"Non-finite measurement at {sample.time_s} s")
        previous = self._last_sample
        if previous is not None and sample.time_s <= previous.time_s:
            raise ValueError("Sample times must be strictly increasing")
        self._advance_clock(sample.time_s)
        self._last_sample = sample

        if sample.value < self.rule.high_limit:
            reset, cleared = self._first_high_s is not None, self._alarm_open
            self._first_high_s = None
            self._alarm_open = False
            return Observation(sample, None, timer_reset=reset, alarm_cleared=cleared)

        # A new sequence of high samples may start while the previous alarm is still open.
        stale_gap = (
            previous is not None and self.max_age_s is not None
            and sample.time_s - previous.time_s > self.max_age_s
        )
        if self._first_high_s is None or stale_gap:
            self._first_high_s = sample.time_s
        elapsed_s = sample.time_s - self._first_high_s
        opened_now = elapsed_s >= self.rule.persistence_s and not self._alarm_open
        self._alarm_open = self._alarm_open or opened_now
        return Observation(sample, elapsed_s, alarm_opened=opened_now, alarm_open=self._alarm_open)


def replay(
    samples: Iterable[Sample], rule: TemperatureRule, *,
    max_age_s: int | None = None, clock_ticks_s: Sequence[int] = (),
) -> tuple[list[Observation], list[ClockReading]]:
    if any(type(t) is not int or t < 0 for t in clock_ticks_s):
        raise ValueError("clock_ticks_s must contain nonnegative integer seconds")
    if any(b <= a for a, b in zip(clock_ticks_s, clock_ticks_s[1:])):
        raise ValueError("clock_ticks_s must be strictly increasing")
    monitor = TemperatureMonitor(rule, max_age_s)
    observations = []
    readings = []
    ticks = iter(clock_ticks_s)
    tick = next(ticks, None)
    for sample in samples:
        # At a shared timestamp, receive the packet before taking a clock reading.
        while tick is not None and tick < sample.time_s:
            readings.append(monitor.advance_to(tick))
            tick = next(ticks, None)
        observations.append(monitor.receive(sample))
    while tick is not None:
        readings.append(monitor.advance_to(tick))
        tick = next(ticks, None)
    if not observations and not readings:
        raise ValueError("Recording contains no samples")
    return observations, readings


def evaluate(samples: Iterable[Sample], rule: TemperatureRule) -> list[Observation]:
    observations, _ = replay(samples, rule)
    return observations
