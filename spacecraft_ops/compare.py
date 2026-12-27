"""List what changed between two mission databases and which operator procedures it affects."""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from .procedures import parameter_index, step_parameters


# BROKEN worked with the old database and fails with the new one. REVIEW still works but its context changed.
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


def alarm_procedures(database: dict) -> dict:
    bindings = database.get("on_alarm_open", {})
    if not isinstance(bindings, dict):
        raise ValueError("on_alarm_open must be a mapping")
    return bindings


def compare_databases(old: dict, new: dict) -> list[Change]:
    """Match parameters by recording channel, so a rename is not mistaken for a removal."""
    old_names, new_names = parameter_index(old["parameters"]), parameter_index(new["parameters"])
    old_bindings, new_bindings = alarm_procedures(old), alarm_procedures(new)
    changes = []
    for channel in sorted(old_names.keys() | new_names.keys()):
        old_name, new_name = old_names.get(channel), new_names.get(channel)
        fields: tuple[str, ...] = ()
        if old_name is not None and new_name is not None:
            before, after = old["parameters"][old_name], new["parameters"][new_name]
            fields = tuple(
                f"{key} {before.get(key, 'none')} -> {after.get(key, 'none')}"
                for key in dict.fromkeys([*before, *after])
                if key != "source" and before.get(key) != after.get(key)
            )
        change = Change(
            channel, old_name, new_name, fields, old_bindings.get(old_name), new_bindings.get(new_name)
        )
        if old_name != new_name or fields or change.old_procedure != change.new_procedure:
            changes.append(change)
    return changes


def alarm_findings(changes: list[Change], new: dict, catalog: dict) -> list[Finding]:
    findings = []
    for change in changes:
        before, after = change.old_procedure, change.new_procedure
        if change.new_name is None:
            if before is not None:
                findings.append((REVIEW, before, f"the {change.old_name} alarm that opened it was removed"))
        elif after is None:
            if before is not None:
                message = f"the {change.new_name} alarm no longer opens it"
                if change.old_name != change.new_name and change.old_name in alarm_procedures(new):
                    message += f", on_alarm_open still lists {change.old_name}"
                findings.append((BROKEN, before, message))
        elif before != after:
            if before is not None:
                findings.append((REVIEW, before, f"the {change.new_name} alarm now opens {after} instead"))
            if after in catalog:
                findings.append((REVIEW, after, f"now opened by the {change.new_name} alarm"))
            else:
                findings.append((BROKEN, after, f"opened by the {change.new_name} alarm but missing from the package"))
        elif change.fields:
            findings.append((REVIEW, after, f"opened by the {change.new_name} alarm: {'; '.join(change.fields)}"))
    return findings


def step_findings(changes: list[Change], old: dict, new: dict, catalog: dict) -> list[Finding]:
    old_channels = {name: channel for channel, name in parameter_index(old["parameters"]).items()}
    new_channels = {name: channel for channel, name in parameter_index(new["parameters"]).items()}
    by_channel = {change.channel: change for change in changes}
    findings = []
    for (procedure_id, step), parameter in step_parameters(catalog).items():
        subject = f"{procedure_id} / {step}"
        channel = old_channels.get(parameter)
        if channel is None:
            # A step that only resolves in the new database has already been updated.
            if parameter not in new_channels:
                findings.append((BROKEN, subject, f"{parameter} is in neither database"))
            continue
        change = by_channel.get(channel)
        if change is None:
            continue
        if change.new_name == parameter:
            if change.fields:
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


def load(path: Path) -> dict:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path}: expected a YAML mapping")
    return document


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
        old, new, package = load(args.old), load(args.new), load(args.procedures)
        catalog = package["procedures"]
        changes = compare_databases(old, new)
        findings = step_findings(changes, old, new, catalog) + alarm_findings(changes, new, catalog)
        header = f"Mission database {old['version']} -> {new['version']} | Procedure package {package['version']}"
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2

    findings.sort()
    broken = sum(status == BROKEN for status, _, _ in findings)
    print(f"{header}\n\nParameter changes")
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
