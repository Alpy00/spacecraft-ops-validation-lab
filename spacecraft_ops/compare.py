"""List what changed between two mission databases and which operator procedures it affects."""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from .database import alarm_rule, load_database, load_package
from .procedures import parameter_index, step_parameters


# BROKEN cannot work with the new database. REVIEW still resolves, but something behind it changed.
BROKEN, REVIEW = "BROKEN", "REVIEW"
Finding = tuple[str, str, str]


@dataclass(frozen=True)
class Change:
    """One recording channel whose mnemonic, definition or alarm procedure differs."""

    channel: str
    old_name: str | None
    new_name: str | None
    fields: tuple[str, ...]
    old_procedure: str | None
    new_procedure: str | None

    def __str__(self) -> str:
        if self.old_name is None:
            return f"{self.new_name} | added, reads channel {self.channel}"
        if self.new_name is None:
            return f"{self.old_name} | removed, read channel {self.channel}"
        name, details = self.new_name, list(self.fields)
        if self.old_name != self.new_name:
            name = f"{self.old_name} -> {self.new_name}"
            details.insert(0, f"renamed, still reads channel {self.channel}")
        if self.old_procedure != self.new_procedure:
            details.append(f"alarm procedure {self.old_procedure or 'none'} -> {self.new_procedure or 'none'}")
        return f"{name} | {'; '.join(details)}"


def as_written(definition: dict, key: str) -> str:
    """Spell a value as YAML does, so that 5, 5.0 and '5' stay distinguishable."""
    if key not in definition:
        return "none"
    text = yaml.safe_dump(definition[key], default_flow_style=True, width=float("inf"))
    return text.removesuffix("...\n").strip()


def compare_databases(old: dict, new: dict) -> list[Change]:
    """Match parameters by recording channel, so a rename is not mistaken for a removal."""
    old_names, new_names = parameter_index(old["parameters"]), parameter_index(new["parameters"])
    old_bindings, new_bindings = old["on_alarm_open"], new["on_alarm_open"]
    changes = []
    for channel in sorted(old_names.keys() | new_names.keys()):
        old_name, new_name = old_names.get(channel), new_names.get(channel)
        fields: tuple[str, ...] = ()
        if old_name is not None and new_name is not None:
            before, after = old["parameters"][old_name], new["parameters"][new_name]
            fields = tuple(
                f"{key} {as_written(before, key)} -> {as_written(after, key)}"
                for key in dict.fromkeys([*before, *after])
                if key != "source" and as_written(before, key) != as_written(after, key)
            )
        change = Change(
            channel, old_name, new_name, fields, old_bindings.get(old_name), new_bindings.get(new_name)
        )
        if old_name != new_name or fields or change.old_procedure != change.new_procedure:
            changes.append(change)
    return changes


def alarm_findings(changes: list[Change], new: dict, catalog: dict) -> list[Finding]:
    """Check every alarm of the new database, including those the comparison itself left unchanged."""
    findings = []
    bindings = new["on_alarm_open"]
    for change in changes:
        before, after = change.old_procedure, change.new_procedure
        if before is None or before == after:
            continue
        if after is not None:
            findings.append((REVIEW, before, f"the {change.new_name} alarm now opens {after} instead"))
            continue
        message = f"the {change.new_name} alarm no longer opens it"
        if change.new_name is None:
            message = f"the {change.old_name} alarm that opened it was removed"
        if change.old_name != change.new_name and change.old_name in bindings:
            message += f", on_alarm_open still lists {change.old_name}"
        findings.append((BROKEN, before, message))

    by_channel = {change.channel: change for change in changes}
    for channel, name in parameter_index(new["parameters"]).items():
        procedure, change = bindings.get(name), by_channel.get(channel)
        if procedure is None:
            continue
        broken = False
        try:
            alarm_rule(channel, name, new["parameters"][name])
        except ValueError as exc:
            broken = True
            findings.append((BROKEN, procedure, f"the {name} alarm cannot run, {exc}"))
        if procedure not in catalog:
            broken = True
            findings.append((BROKEN, procedure, f"opened by the {name} alarm but missing from the package"))
        if broken or change is None:
            continue
        if change.old_procedure != procedure:
            findings.append((REVIEW, procedure, f"now opened by the {name} alarm"))
        elif change.fields:
            findings.append((REVIEW, procedure, f"opened by the {name} alarm: {'; '.join(change.fields)}"))
    return findings


def step_findings(changes: list[Change], old: dict, new: dict, catalog: dict) -> list[Finding]:
    old_channels = {name: channel for channel, name in parameter_index(old["parameters"]).items()}
    new_channels = {name: channel for channel, name in parameter_index(new["parameters"]).items()}
    by_channel = {change.channel: change for change in changes}
    findings = []
    for (procedure_id, step), parameter in step_parameters(catalog).items():
        subject = f"{procedure_id} / {step}"
        # A step that only resolves in the new database has already been updated.
        channel = old_channels.get(parameter, new_channels.get(parameter))
        if channel is None:
            findings.append((BROKEN, subject, f"{parameter} is in neither database"))
            continue
        change = by_channel.get(channel)
        if change is None:
            continue
        if change.new_name == parameter:
            if change.old_name is None:
                findings.append((REVIEW, subject, f"reads {parameter}, which is new: channel {channel}"))
            elif change.fields:
                findings.append((REVIEW, subject, f"reads {parameter}: {'; '.join(change.fields)}"))
            continue
        if change.new_name is None:
            message = f"{parameter} was removed"
        else:
            message = "; ".join([f"use {change.new_name} instead of {parameter}", *change.fields])
        if parameter in new_channels:
            message += f". {parameter} now reads channel {new_channels[parameter]}"
        findings.append((BROKEN, subject, message))
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="Mission database in use.")
    parser.add_argument("new", type=Path, help="Candidate mission database.")
    parser.add_argument(
        "--procedures", type=Path, default=Path("procedures/v1.yaml"),
        help="Procedure package written for the old database.",
    )
    args = parser.parse_args()
    try:
        old, new, package = load_database(args.old), load_database(args.new), load_package(args.procedures)
        catalog = package["procedures"]
        changes = compare_databases(old, new)
        findings = step_findings(changes, old, new, catalog) + alarm_findings(changes, new, catalog)
    except (OSError, OverflowError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2

    findings.sort()
    broken = sum(status == BROKEN for status, _, _ in findings)
    print(f"Mission database {old['version']} -> {new['version']} | Procedure package {package['version']}")
    print("\nParameter changes")
    for change in changes or ["none"]:
        print(f"  {change}")
    print("\nAffected procedures")
    for status, subject, message in findings:
        print(f"  {status} {subject} | {message}")
    if not findings:
        print("  none")
    print(f"\nParameters changed: {len(changes)} | Broken: {broken} | To review: {len(findings) - broken}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
