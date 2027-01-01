"""Replay a fixed recording, print measured evidence and compare it with the scenario."""

import csv
from pathlib import Path

from .acceptance import check_expectations
from .alarms import Observation, replay
from .database import alarm_rule, load_database, load_mapping, load_package
from .procedures import check_procedure_references, parameter_index
from .telemetry import INTEGER, REAL, ClockReading, Sample, exact


def read_recording(path: Path) -> list[Sample]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != ["time_s", "parameter", "value"]:
            raise ValueError(f"{path}: expected CSV header time_s,parameter,value")
        samples = []
        for row in rows:
            try:
                if None in row or None in row.values():
                    raise ValueError("expected exactly three fields")
                if not INTEGER.fullmatch(row["time_s"]) or not REAL.fullmatch(row["value"]):
                    raise ValueError("time_s must be a decimal integer and value a decimal number")
                samples.append(Sample(int(row["time_s"]), row["parameter"], float(row["value"])))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}, row {rows.line_num}: {exc}") from exc
    return samples


def print_replay(
    observations: list[Observation], unit: str, procedure_id: str | None, procedure: dict | None
) -> None:
    print(f"\n{'Time (s)':>8}  {f'Value ({unit})':>12}  {'High elapsed (s)':>16}  Alarm   Event")
    for observation in observations:
        elapsed = observation.high_elapsed_s
        event = "-"
        if observation.timer_reset:
            event = "Alarm cleared, timer reset" if observation.alarm_cleared else "Below limit, timer reset"
        elif observation.alarm_opened:
            if procedure is not None:
                event = f"Alarm opened -> {procedure_id}"
            else:
                event = f"Alarm opened -> unresolved procedure ({procedure_id or 'unassigned'})"
        elif elapsed == 0:
            event = (
                "High sample after gap, alarm remains open"
                if observation.alarm_open else "Reached high limit, timer started"
            )
        sample = observation.sample
        elapsed_text = "-" if elapsed is None else str(elapsed)
        state = "OPEN" if observation.alarm_open else "CLEAR"
        print(f"{sample.time_s:8}  {exact(sample.value):>12}  {elapsed_text:>16}  {state:6}  {event}")

    if procedure is not None and any(row.alarm_opened for row in observations):
        print(f"\nOperator procedure {procedure_id} | {procedure['title']}")
        for step in procedure["steps"]:
            print(f"  {step['name']} [{step['parameter']}] | {step['instruction']}")


def print_clock_readings(readings: list[ClockReading], unit: str) -> None:
    print(f"\nClock checks | FRESH through age {readings[0].max_age_s} s")
    value_header = f"Last value ({unit})"
    print(f"{'Clock (s)':>9}  {'Last packet (s)':>15}  {value_header:>17}  {'Age (s)':>7}  Freshness  Alarm")
    for reading in readings:
        sample = reading.last_sample
        last_time = "-" if sample is None else str(sample.time_s)
        value = "-" if sample is None else exact(sample.value)
        age = "-" if reading.age_s is None else str(reading.age_s)
        alarm = "OPEN" if reading.alarm_open else "CLEAR"
        print(f"{reading.time_s:9}  {last_time:>15}  {value:>17}  {age:>7}  {reading.freshness:9}  {alarm}")


def run_scenario(
    scenario_path: Path, database: dict, database_path: Path, package: dict, procedures_path: Path
) -> bool:
    scenario = load_mapping(scenario_path, "requirement", "description", "expected")
    kind = scenario.get("kind", "replay")
    requirement = scenario["requirement"]
    print(f"{requirement} | {scenario['description']}")
    versions = f"Mission database {database['version']} | Procedure package {package['version']}"
    if kind == "procedure_references":
        print(f"{versions} | Static package check")
        passed = check_procedure_references(
            database["parameters"], package["procedures"], scenario["expected"],
            database_path, procedures_path,
        )
        print(f"{'PASS' if passed else 'FAIL'} {requirement}")
        return passed
    if kind != "replay":
        raise ValueError(f"Unknown scenario kind: {kind}")
    channel, recording = scenario.get("parameter"), scenario.get("recording")
    if not all(isinstance(text, str) and text for text in (channel, recording)):
        raise ValueError(f"{scenario_path}: a replay scenario needs a parameter and a recording")
    parameter = parameter_index(database["parameters"]).get(channel)
    if parameter is None:
        print(f"{versions}\nFAIL parameter: nothing in {database_path} reads recording channel {channel}")
        print(f"  Review {database_path} -> parameters.\nFAIL {requirement}")
        return False
    rule, max_age_s = alarm_rule(channel, parameter, database["parameters"][parameter])
    recording_path = scenario_path.parent / recording
    ticks = scenario.get("clock_ticks_s", [])
    if not isinstance(ticks, list):
        raise ValueError("clock_ticks_s must be a list of mission times")
    if ticks and max_age_s is None:
        print(f"{versions}\nFAIL freshness: {database_path} sets no limit for the age of {parameter}")
        print(f"  Review {database_path} -> parameters.{parameter}.max_age_s.\nFAIL {requirement}")
        return False
    observations, readings = replay(
        read_recording(recording_path), rule, max_age_s=max_age_s, clock_ticks_s=ticks
    )
    procedure_id = database["on_alarm_open"].get(parameter)
    procedure = package["procedures"].get(procedure_id)
    resolved_id = procedure_id if procedure is not None else None
    procedures_on_open = [resolved_id for row in observations if row.alarm_opened]

    print(f"{versions} | Recording {recording_path.name}")
    print(f"Recording channel {channel} -> mission parameter {parameter}")
    print(f"Rule: {parameter} >= {exact(rule.high_limit)} {rule.unit} for {rule.persistence_s} s")
    print_replay(observations, rule.unit, procedure_id, procedure)
    if readings:
        print_clock_readings(readings, rule.unit)
    print()
    passed = check_expectations(
        scenario["expected"], observations, procedures_on_open,
        rule_path=f"{database_path} -> parameters.{parameter}",
        recording_path=recording_path,
        procedure_hint=f"{database_path} -> on_alarm_open.{parameter} and {procedures_path} -> procedures",
        unit=rule.unit,
        clock_readings=readings,
    )
    print(f"{'PASS' if passed else 'FAIL'} {requirement}")
    return passed


def run_campaign(
    database_path: Path, scenario_path: Path | list[Path], procedures_path: Path = Path("procedures/v1.yaml")
) -> bool:
    scenarios = [scenario_path] if isinstance(scenario_path, Path) else scenario_path
    if not scenarios:
        raise ValueError("Select at least one scenario")
    database, package = load_database(database_path), load_package(procedures_path)
    results = []
    for path in scenarios:
        if results:
            print()
        results.append(run_scenario(path, database, database_path, package, procedures_path))
    if len(results) > 1:
        print(f"\nCampaign: {sum(results)}/{len(results)} scenarios passed")
    return all(results)
