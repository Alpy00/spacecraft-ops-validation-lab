"""Compare replay evidence with the operator's scenario expectations."""

from math import isfinite
from pathlib import Path

from .alarms import Observation
from .telemetry import ClockReading


def report_check(name: str, wanted: object, actual: object, matches: bool, hint: str) -> bool:
    print(f"{'PASS' if matches else 'FAIL'} {name}: expected {wanted}, observed {actual}")
    if not matches:
        print(f"  Review {hint}.")
    return matches


def check_clock_readings(
    expected: dict | None, readings: list[ClockReading], rule_path: str, recording_path: Path
) -> bool:
    if not isinstance(expected, dict) or not expected:
        raise ValueError("Scheduled ticks require a nonempty expected.clock_checks mapping")
    fields = {"last_sample_s", "last_value", "age_s", "freshness", "alarm"}
    for t, row in expected.items():
        if type(t) is not int or t < 0 or not isinstance(row, dict) or row.keys() != fields:
            raise ValueError(f"Invalid expected.clock_checks entry at {t!r}, required fields: {sorted(fields)}")
        for field in ("last_sample_s", "age_s"):
            value = row[field]
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError(f"Expected {field} at {t} s must be nonnegative integer seconds or null")
        value = row["last_value"]
        if value is not None and (type(value) not in (float, int) or not isfinite(value)):
            raise ValueError(f"Expected last_value at {t} s must be finite or null")
        if row["freshness"] not in ("FRESH", "STALE", "NO_DATA") or row["alarm"] not in ("OPEN", "CLEAR"):
            raise ValueError(f"Invalid expected freshness or alarm state at {t} s")

    expected_times = sorted(expected)
    actual_times = [reading.time_s for reading in readings]
    checks = [report_check(
        "clock_ticks_s", expected_times, actual_times, expected_times == actual_times,
        "clock_ticks_s and expected.clock_checks in the scenario",
    )]
    for reading in readings:
        if reading.time_s not in expected:
            continue
        sample = reading.last_sample
        actual = {
            "last_sample_s": sample.time_s if sample else None,
            "last_value": sample.value if sample else None,
            "age_s": reading.age_s,
            "freshness": reading.freshness,
            "alarm": "OPEN" if reading.alarm_open else "CLEAR",
        }
        wanted = expected[reading.time_s]
        checks.append(actual == wanted)
        for field, observed in actual.items():
            if wanted[field] != observed:
                hint = f"the last accepted packet in {recording_path} and the test clock"
                if field == "freshness":
                    hint = f"{rule_path}.max_age_s"
                elif field == "alarm":
                    hint = f"alarm transitions for {rule_path} during packet loss"
                report_check(f"clock {reading.time_s} s {field}", wanted[field], observed, False, hint)
    passed = all(checks)
    if passed:
        print("PASS clock evidence: last measurement, age, freshness and alarm match at every tick")
    return passed


def check_expectations(
    expected: dict,
    observations: list[Observation],
    procedures_on_open: list[str | None],
    rule_path: str,
    recording_path: Path,
    procedure_hint: str,
    unit: str,
    clock_readings: list[ClockReading] | None = None,
) -> bool:
    exact_fields = {"unit", "high_sample_times_s", "timer_reset_times_s", "alarm_open_times_s"}
    window_fields = {"unit", "high_sample_times_s", "timer_reset_times_s", "alarm_open_window_s"}
    if not isinstance(expected, dict) or expected.keys() - {"procedure_on_open", "clock_checks"} not in (
        exact_fields, window_fields
    ):
        raise ValueError(
            "Scenario expectations require unit, high_sample_times_s, timer_reset_times_s and either "
            "alarm_open_times_s or alarm_open_window_s. Optional fields are procedure_on_open and clock_checks."
        )
    for name, times in expected.items():
        if name == "clock_checks":
            continue
        if name == "unit":
            if not isinstance(times, str) or not times.strip():
                raise ValueError("unit must name the expected engineering unit")
        elif name == "procedure_on_open":
            if not isinstance(times, str) or not times.strip():
                raise ValueError("procedure_on_open must name a procedure")
        elif not isinstance(times, list) or any(type(t) is not int or t < 0 for t in times):
            raise ValueError(f"{name} must be a list of nonnegative integer times")

    high = [row.sample.time_s for row in observations if row.high_elapsed_s is not None]
    resets = [row.sample.time_s for row in observations if row.timer_reset]
    openings = [row.sample.time_s for row in observations if row.alarm_opened]
    checks = [report_check("unit", expected["unit"], unit, expected["unit"] == unit, f"{rule_path}.unit")]
    for name, actual, hint in (
        ("high_sample_times_s", high, f"{rule_path}.high_limit"),
        ("timer_reset_times_s", resets, f"the below-limit samples in {recording_path}"),
    ):
        checks.append(report_check(name, expected[name], actual, expected[name] == actual, hint))

    timing_hint = f"{rule_path}.persistence_s and the alarm opening times"
    if "alarm_open_window_s" in expected:
        window = expected["alarm_open_window_s"]
        if len(window) != 2 or window[0] > window[1]:
            raise ValueError("alarm_open_window_s needs two ordered, inclusive bounds")
        in_window = len(openings) == 1 and window[0] <= openings[0] <= window[1]
        checks.append(report_check(
            "alarm_open_window_s", f"one opening in {window}", openings, in_window, timing_hint
        ))
    else:
        times = expected["alarm_open_times_s"]
        checks.append(report_check("alarm_open_times_s", times, openings, times == openings, timing_hint))

    if "procedure_on_open" in expected:
        wanted = [expected["procedure_on_open"]]
        checks.append(report_check(
            "procedure_on_open", wanted, procedures_on_open, wanted == procedures_on_open, procedure_hint
        ))
    if "clock_checks" in expected or clock_readings:
        checks.append(check_clock_readings(
            expected.get("clock_checks"), clock_readings or [], rule_path, recording_path
        ))
    return all(checks)
