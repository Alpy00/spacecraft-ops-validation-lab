"""Run the three release cases through the operator CLI and optionally save their evidence."""

import argparse
import re
import subprocess
import sys
from pathlib import Path


REQUIREMENTS = ("REQ-RW-TEMP-001", "REQ-RW-TEMP-002", "REQ-RW-TEMP-003", "REQ-RW-PROC-004")
CASES = (("v1", "v1", 0), ("v2", "v1", 1), ("v2", "v2", 0))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Write a Markdown report with the full CLI transcripts.")
    args = parser.parse_args()
    table = [
        "| Database | Procedures | Transient | Sustained | Dropout | Step references | CLI exit | Decision |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    evidence = []
    diagnostics = []
    verified = True
    for database, procedures, expected_exit in CASES:
        inputs = ["--database", f"mission_db/{database}.yaml", "--procedures", f"procedures/{procedures}.yaml"]
        run = subprocess.run(
            [sys.executable, "-m", "spacecraft_ops", *inputs],
            text=True, capture_output=True, check=False,
        )
        transcript = run.stdout + run.stderr
        results = re.findall(r"^(PASS|FAIL) (REQ-[A-Z0-9-]+)$", transcript, re.MULTILINE)
        expected = [("PASS", req) for req in REQUIREMENTS]
        if expected_exit == 1:
            expected[-1] = ("FAIL", REQUIREMENTS[-1])
            diagnostics = [
                line for line in run.stdout.splitlines()
                if line.startswith(("FAIL PROC-", "  In procedures/"))
            ]
        if run.returncode != expected_exit or results != expected:
            verified = False
            print(f"Unexpected campaign result for {database}/{procedures}\n{transcript}", file=sys.stderr)
        by_requirement = {req: status for status, req in results}
        cells = [by_requirement.get(req, "MISSING") for req in REQUIREMENTS]
        decision = {0: "ACCEPT", 1: "REJECT"}.get(run.returncode, "INPUT ERROR")
        row = [database, procedures, *cells, str(run.returncode), decision]
        table.append("| " + " | ".join(row) + " |")
        evidence.extend([
            f"<details><summary>Database {database} with procedures {procedures} ({decision})</summary>",
            "", "```sh", "python -m spacecraft_ops " + " ".join(inputs), "```", "",
            "```text", transcript.rstrip(), "```", "", "</details>", "",
        ])

    summary = "\n".join(table)
    diagnostic = "\n".join(diagnostics)
    print(summary)
    if diagnostic:
        print(f"\n{diagnostic}")
    if args.report:
        report = [
            "# Spacecraft operations acceptance report", "",
            "The same four requirements and two fixed synthetic recordings were used in all three runs. "
            "Each decision and exit code below comes from a separate invocation of the operator CLI.", "",
            summary, "", "## Release finding", "", "```text", diagnostic, "```", "",
            "## Execution evidence", "",
            "Expand a run to see the measurements, event times, procedure steps and requirement verdicts.",
            "", *evidence,
        ]
        try:
            args.report.write_text("\n".join(report), encoding="utf-8")
        except OSError as exc:
            print(f"Input error: {exc}", file=sys.stderr)
            return 2
    return 0 if verified else 1


if __name__ == "__main__":
    sys.exit(main())
