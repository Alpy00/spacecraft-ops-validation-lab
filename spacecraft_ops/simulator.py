"""Emit the two deterministic, one-hertz wheel temperature profiles as replayable CSV."""

import argparse
import csv
import sys
from collections.abc import Iterator

from .telemetry import Sample


PROFILES = {
    "transient_spike": (58, 59, 70, 74, 72, 64, 62),
    "sustained_heating": (60, 68, 70, 71, 72.5, 73, 74, 75.5, 76, 75, 74.5),
}


def simulate(profile: str) -> Iterator[Sample]:
    for time_s, value in enumerate(PROFILES[profile]):
        yield Sample(time_s, "RW1_TEMP", float(value))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("time_s", "parameter", "value"))
    for sample in simulate(args.profile):
        writer.writerow((sample.time_s, sample.parameter, sample.value))


if __name__ == "__main__":
    main()
