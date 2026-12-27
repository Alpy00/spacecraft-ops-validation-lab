"""Read parameters and limit checks from SCOS-2000 import tables pcf.dat, ocf.dat and ocp.dat.

Column order, lengths and mandatory fields follow the SCOS-2000 Database Import ICD
(EGOS-MCS-S2K-ICD-0001, issue 6.7 draft A). Calibrations, validity conditions, synthetic
parameters and checks other than soft and hard limits are reported as unsupported.
"""

import argparse
import re
import sys
from dataclasses import dataclass
from math import isfinite
from pathlib import Path


# C is text, N is an integer, the number is the maximum length and * marks a mandatory field.
COLUMNS = {
    "pcf": {
        "PCF_NAME": "C8*", "PCF_DESCR": "C24", "PCF_PID": "N10", "PCF_UNIT": "C4", "PCF_PTC": "N2*",
        "PCF_PFC": "N5*", "PCF_WIDTH": "N6", "PCF_VALID": "C8", "PCF_RELATED": "C8", "PCF_CATEG": "C1*",
        "PCF_NATUR": "C1*", "PCF_CURTX": "C10", "PCF_INTER": "C1", "PCF_USCON": "C1", "PCF_DECIM": "N3",
        "PCF_PARVAL": "C14", "PCF_SUBSYS": "C8", "PCF_VALPAR": "N5", "PCF_SPTYPE": "C1", "PCF_CORR": "C1",
        "PCF_OBTID": "N5", "PCF_DARC": "C1", "PCF_ENDIAN": "C1",
    },
    "ocf": {
        "OCF_NAME": "C8*", "OCF_NBCHCK": "N2*", "OCF_NBOOL": "N2*", "OCF_INTER": "C1*", "OCF_CODIN": "C1*",
    },
    "ocp": {
        "OCP_NAME": "C8*", "OCP_POS": "N2*", "OCP_TYPE": "C1*", "OCP_LVALU": "C14", "OCP_HVALU": "C14",
        "OCP_RLCHK": "C8", "OCP_VALPAR": "N5",
    },
}
# The ICD reads a leading zero as octal and 0x as hexadecimal. This reader accepts decimal only.
INTEGER = re.compile(r"[+-]?(0|[1-9][0-9]*)")
REAL = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")
SEVERITY = {"S": "soft", "H": "hard"}

Row = tuple[str, dict[str, str]]


@dataclass(frozen=True)
class LimitCheck:
    severity: str
    low: float
    high: float


@dataclass(frozen=True)
class Parameter:
    name: str
    description: str
    unit: str
    consecutive_samples: int | None
    checks: tuple[LimitCheck, ...]


def field_problem(name: str, rule: str, value: str) -> str | None:
    length = int(rule[1:].rstrip("*"))
    if not value.strip():
        return f"{name} is mandatory" if rule.endswith("*") else None
    if len(value) > length:
        return (
            f"{name} '{value}' has {len(value)} characters and the limit is {length}. "
            f"SCOS-2000 would truncate it to '{value[:length]}'"
        )
    if rule.startswith("N") and not INTEGER.fullmatch(value):
        return f"{name} '{value}' must be a decimal integer"
    return None


def read_table(folder: Path, table: str, problems: list[str]) -> list[Row]:
    columns = COLUMNS[table]
    path = folder / f"{table}.dat"
    try:
        lines = path.read_text(encoding="ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: expected ASCII text") from exc
    rows = []
    for number, line in enumerate(lines, 1):
        where = f"{path.name} line {number}"
        values = line.split("\t")
        if len(values) < len(columns):
            problems.append(f"{where}: expected {len(columns)} tab-separated fields, found {len(values)}")
            continue
        # Missions may append their own fields after the standard ones.
        row = dict(zip(columns, values))
        found = [field_problem(name, rule, row[name]) for name, rule in columns.items()]
        problems.extend(f"{where}: {problem}" for problem in found if problem)
        rows.append((where, row))
    return rows


def index_by_name(rows: list[Row], key: str, problems: list[str]) -> dict[str, Row]:
    indexed = {}
    for where, row in rows:
        if row[key] in indexed:
            problems.append(f"{where}: duplicate {key} {row[key]}")
        indexed[row[key]] = (where, row)
    return indexed


def read_limits(rows: list[Row], coding: str, problems: list[str]) -> tuple[LimitCheck, ...]:
    pattern = INTEGER if coding == "I" else REAL
    checks = []
    for where, row in rows:
        limits = (row["OCP_LVALU"], row["OCP_HVALU"])
        if not all(pattern.fullmatch(text) and isfinite(float(text)) for text in limits):
            problems.append(f"{where}: OCP_LVALU and OCP_HVALU must both be numbers of type {coding}")
            continue
        low, high = map(float, limits)
        if low > high:
            problems.append(f"{where}: low limit {low:g} is above high limit {high:g}")
        checks.append(LimitCheck(SEVERITY[row["OCP_TYPE"]], low, high))
    return tuple(checks)


def link_tables(tables: dict[str, list[Row]], problems: list[str]) -> list[Parameter]:
    definitions = index_by_name(tables["pcf"], "PCF_NAME", problems)
    monitoring = index_by_name(tables["ocf"], "OCF_NAME", problems)
    limits: dict[str, list[Row]] = {}
    for where, row in tables["ocp"]:
        if row["OCP_NAME"] not in monitoring:
            problems.append(f"{where}: {row['OCP_NAME']} has no record in ocf.dat")
        limits.setdefault(row["OCP_NAME"], []).append((where, row))
    order = [(row["OCP_NAME"], int(row["OCP_POS"])) for _, row in tables["ocp"]]
    if order != sorted(set(order)):
        problems.append("ocp.dat: records must be unique and sorted by OCP_NAME and OCP_POS")
    for name, (where, _) in monitoring.items():
        if name not in definitions:
            problems.append(f"{where}: {name} has no record in pcf.dat")

    parameters = []
    for name, (where, definition) in definitions.items():
        if (definition["PCF_CATEG"], definition["PCF_NATUR"]) != ("N", "R"):
            problems.append(f"{where}: only numerical telemetry (PCF_CATEG N, PCF_NATUR R) is supported")
        if definition["PCF_CURTX"] or definition["PCF_VALID"]:
            problems.append(f"{where}: PCF_CURTX calibrations and PCF_VALID conditions are not supported")
        samples = None
        checks: tuple[LimitCheck, ...] = ()
        if name in monitoring:
            where, monitor = monitoring[name]
            rows = limits.get(name, [])
            samples = int(monitor["OCF_NBCHCK"])
            coding = monitor["OCF_CODIN"]
            types = [row["OCP_TYPE"] for _, row in rows]
            if samples < 1:
                problems.append(f"{where}: OCF_NBCHCK must be at least 1")
            if int(monitor["OCF_NBOOL"]) != len(rows):
                problems.append(f"{where}: OCF_NBOOL is {monitor['OCF_NBOOL']}, ocp.dat has {len(rows)} for {name}")
            if monitor["OCF_INTER"] != "U":
                problems.append(f"{where}: OCF_INTER must be U because calibrations are not supported")
            if coding != ("R" if int(definition["PCF_PTC"]) == 5 else "I"):
                problems.append(f"{where}: OCF_CODIN {coding} does not fit PCF_PTC {definition['PCF_PTC']}")
            if any(row["OCP_RLCHK"] for _, row in rows):
                problems.append(f"{where}: conditional checks (OCP_RLCHK) are not supported for {name}")
            if types not in (["S"], ["H"], ["S", "H"]):
                problems.append(f"{where}: {name} needs a soft check, a hard check or both in that order, found {types}")
            else:
                checks = read_limits(rows, coding, problems)
        parameters.append(Parameter(name, definition["PCF_DESCR"], definition["PCF_UNIT"], samples, checks))
    return parameters


def read_database(folder: Path) -> list[Parameter]:
    """Return every parameter, or raise one ValueError that lists all problems found."""
    problems: list[str] = []
    tables = {table: read_table(folder, table, problems) for table in COLUMNS}
    # Broken fields would cause misleading follow-up problems between the tables.
    parameters = [] if problems else link_tables(tables, problems)
    if problems:
        raise ValueError("\n  ".join([str(folder), *problems]))
    return parameters


def main() -> int:
    parser = argparse.ArgumentParser(description="Check and list a SCOS-2000 style parameter database.")
    parser.add_argument("folder", type=Path, nargs="?", default=Path("mission_db/scos2000"))
    args = parser.parse_args()
    try:
        parameters = read_database(args.folder)
    except (OSError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    print(f"SCOS-2000 tables {args.folder} | {len(parameters)} parameters")
    print(f"{'Name':8}  {'Unit':4}  {'Samples':>7}  {'Check':5}  {'Low':>8}  {'High':>8}  Description")
    for parameter in parameters:
        samples = "-" if parameter.consecutive_samples is None else parameter.consecutive_samples
        for check in parameter.checks or (None,):
            limits = f"{'-':5}  {'-':>8}  {'-':>8}"
            if check is not None:
                limits = f"{check.severity:5}  {check.low:8g}  {check.high:8g}"
            print(f"{parameter.name:8}  {parameter.unit:4}  {samples:>7}  {limits}  {parameter.description}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
