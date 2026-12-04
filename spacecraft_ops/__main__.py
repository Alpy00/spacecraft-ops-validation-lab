import argparse
import csv
import sys
from pathlib import Path

import yaml

from .campaign import run_campaign


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay a synthetic spacecraft acceptance scenario.")
    parser.add_argument("--database", type=Path, default=Path("mission_db/v1.yaml"))
    parser.add_argument("--procedures", type=Path, default=Path("procedures/v1.yaml"))
    parser.add_argument("--scenario", type=Path, action="append", help="Select one scenario. Repeat to run several.")
    args = parser.parse_args()
    scenarios = args.scenario or [
        Path("scenarios/transient_spike.yaml"),
        Path("scenarios/sustained_heating.yaml"),
        Path("scenarios/telemetry_loss.yaml"),
        Path("scenarios/procedure_references.yaml"),
    ]
    try:
        passed = run_campaign(args.database, scenarios, args.procedures)
    except (OSError, csv.Error, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
