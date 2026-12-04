import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_demo(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "spacecraft_ops", *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
