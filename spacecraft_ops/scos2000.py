"""Read parameters and limit checks from SCOS-2000 import tables vdf.dat, pcf.dat, ocf.dat and ocp.dat.

Column order, lengths, mandatory fields, type codes and naming rules follow the SCOS-2000 Database
Import ICD (EGOS-MCS-S2K-ICD-0001, issue 6.7 draft A). Calibrations, validity conditions, synthetic
parameters and checks other than soft and hard limits are reported as unsupported.
"""

import argparse
import re
import sys
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from .telemetry import INTEGER, REAL, exact


# C is text, N is an integer, the number is the maximum length and * marks a mandatory field.
COLUMNS = {
    "vdf": {
        "VDF_NAME": "C8*", "VDF_COMMENT": "C32", "VDF_DOMAINID": "N5", "VDF_RELEASE": "N5", "VDF_ISSUE": "N5",
    },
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
# Older files may omit the fields that later ICD issues appended to these tables.
OLDEST_WIDTH = {"vdf": 2, "pcf": 19}
CHOICES = {
    "PCF_INTER": "PF", "PCF_USCON": "YN", "PCF_SPTYPE": "ER", "PCF_CORR": "YN", "PCF_DARC": "01",
    "PCF_ENDIAN": "BL",
}
RANGES = {
    "VDF_DOMAINID": (0, 2**16 - 1), "VDF_RELEASE": (0, 2**16 - 1), "VDF_ISSUE": (0, 2**16 - 1),
    "PCF_PID": (0, 2**32 - 1), "PCF_PTC": (1, 13), "OCF_NBCHCK": (1, 99), "OCF_NBOOL": (1, 16),
}
# Format codes of the numerical telemetry types in Appendix A, by PCF_PTC.
FORMATS = {1: range(1), 2: range(1, 33), 3: range(15), 4: range(15), 5: range(1, 4)}
NAME = re.compile(r"(?!VAR|GVAR)[A-Za-z0-9_+.-]+")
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
    # The ICD reads a leading zero as octal and 0x as hexadecimal. This reader accepts decimal only.
    if rule.startswith("N") and not INTEGER.fullmatch(value):
        return f"{name} '{value}' must be a decimal integer"
    if name in RANGES and not RANGES[name][0] <= int(value) <= RANGES[name][1]:
        return f"{name} {value} is outside {RANGES[name][0]} to {RANGES[name][1]}"
    if name in CHOICES and value not in CHOICES[name]:
        return f"{name} '{value}' must be one of {', '.join(CHOICES[name])}"
    if name == "PCF_NAME" and not NAME.fullmatch(value):
        return f"{name} '{value}' has a reserved prefix (VAR, GVAR) or a character outside A-Z, 0-9, _ + - ."
    return None


def read_table(folder: Path, table: str, problems: list[str]) -> list[Row]:
    columns = COLUMNS[table]
    path = folder / f"{table}.dat"
    content = path.read_bytes()
    try:
        lines = content.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        line = content.count(b"\n", 0, exc.start) + 1
        raise ValueError(f"{path} line {line}: expected ASCII text") from exc
    if table in ("vdf", "pcf") and not lines:
        problems.append(f"{path.name}: expected at least one record")
    rows = []
    for number, line in enumerate(lines, 1):
        where = f"{path.name} line {number}"
        # An optional field that holds only spaces has no value.
        values = [value if value.strip() else "" for value in line.split("\t")]
        oldest = OLDEST_WIDTH.get(table, len(columns))
        if len(values) < oldest:
            problems.append(f"{where}: expected at least {oldest} tab-separated fields, found {len(values)}")
            continue
        values += [""] * (len(columns) - len(values))
        # Missions may append their own fields after the standard ones.
        row = dict(zip(columns, values))
        found = [field_problem(name, rule, row[name]) for name, rule in columns.items()]
        problems.extend(f"{where}: {problem}" for problem in found if problem)
        rows.append((where, row))
    return rows


def check_unique(rows: list[Row], key: str, problems: list[str]) -> None:
    """The ICD compares names without regard to case, and its importer does not warn about them."""
    seen = set()
    for where, row in rows:
        value = row[key].upper()
        if value and value in seen:
            problems.append(f"{where}: duplicate {key} {row[key]}")
        seen.add(value)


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
            problems.append(f"{where}: low limit {exact(low)} is above high limit {exact(high)}")
        check = LimitCheck(SEVERITY[row["OCP_TYPE"]], low, high)
        if checks and (low > checks[0].low or high < checks[0].high):
            problems.append(f"{where}: the hard limits must not be tighter than the soft limits")
        checks.append(check)
    return tuple(checks)


def link_tables(tables: dict[str, list[Row]], problems: list[str]) -> list[Parameter]:
    for table, key in (("pcf", "PCF_NAME"), ("pcf", "PCF_PID"), ("ocf", "OCF_NAME")):
        check_unique(tables[table], key, problems)
    definitions = {row["PCF_NAME"]: (where, row) for where, row in tables["pcf"]}
    monitoring = {row["OCF_NAME"]: (where, row) for where, row in tables["ocf"]}
    limits: dict[str, list[Row]] = {}
    for where, row in tables["ocp"]:
        if row["OCP_NAME"] not in monitoring:
            problems.append(f"{where}: {row['OCP_NAME']} has no record in ocf.dat")
        limits.setdefault(row["OCP_NAME"], []).append((where, row))
    order = [(row["OCP_NAME"], int(row["OCP_POS"])) for _, row in tables["ocp"]]
    for (where, _), previous, current in zip(tables["ocp"][1:], order, order[1:]):
        if current <= previous:
            problems.append(f"{where}: records must be unique and sorted by OCP_NAME and OCP_POS")
    for name, (where, _) in monitoring.items():
        if name not in definitions:
            problems.append(f"{where}: {name} has no record in pcf.dat")

    parameters = []
    for name, (where, definition) in definitions.items():
        type_code, format_code = int(definition["PCF_PTC"]), int(definition["PCF_PFC"])
        kind = (definition["PCF_CATEG"], definition["PCF_NATUR"])
        if kind != ("N", "R") or type_code not in FORMATS:
            problems.append(
                f"{where}: only numerical telemetry (PCF_CATEG N, PCF_NATUR R, PCF_PTC 1 to 5) is supported"
            )
        elif format_code not in FORMATS[type_code]:
            problems.append(f"{where}: PCF_PFC {format_code} is not a telemetry format of PCF_PTC {type_code}")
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
            if int(monitor["OCF_NBOOL"]) != len(rows):
                problems.append(f"{where}: OCF_NBOOL is {monitor['OCF_NBOOL']}, ocp.dat has {len(rows)} for {name}")
            if monitor["OCF_INTER"] != "U":
                problems.append(f"{where}: OCF_INTER must be U because calibrations are not supported")
            if coding != ("R" if type_code == 5 else "I"):
                problems.append(f"{where}: OCF_CODIN {coding} does not fit PCF_PTC {definition['PCF_PTC']}")
            if any(row["OCP_RLCHK"] for _, row in rows):
                problems.append(f"{where}: conditional checks (OCP_RLCHK) are not supported for {name}")
            if types not in (["S"], ["H"], ["S", "H"]):
                problems.append(
                    f"{where}: {name} needs a soft check, a hard check or both in that order, found {types}"
                )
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
                limits = f"{check.severity:5}  {exact(check.low):>8}  {exact(check.high):>8}"
            print(f"{parameter.name:8}  {parameter.unit:4}  {samples:>7}  {limits}  {parameter.description}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
