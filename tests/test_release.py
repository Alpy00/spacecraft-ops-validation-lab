import subprocess
import sys

import pytest
import yaml

from spacecraft_ops.campaign import read_recording
from spacecraft_ops.simulator import simulate

from .cli import ROOT, run_demo


@pytest.mark.parametrize(("database", "procedures", "exit_code"), [
    ("v1", "v1", 0), ("v2", "v1", 1), ("v2", "v2", 0),
])
def test_release_matrix(database, procedures, exit_code):
    result = run_demo("--database", f"mission_db/{database}.yaml", "--procedures", f"procedures/{procedures}.yaml")
    assert result.returncode == exit_code, result.stderr or result.stdout
    for number in ("001", "002", "003"):
        assert f"PASS REQ-RW-TEMP-{number}" in result.stdout
    if exit_code == 1:
        assert "FAIL REQ-RW-PROC-004" in result.stdout
        assert "FAIL PROC-RW-OT-001 / Verify wheel temperature | parameter RW1_TEMP is absent" in result.stdout
        assert "set this step's parameter to RW1_HOUSING_TEMP" in result.stdout
        assert "Campaign: 3/4" in result.stdout
    else:
        assert "PASS REQ-RW-PROC-004" in result.stdout
        assert "Campaign: 4/4" in result.stdout


@pytest.mark.parametrize(("field", "value", "evidence"), [
    ("unit", "K", "FAIL unit: expected degC, observed K"),
    ("high_limit", 69.9, "FAIL high_sample_times_s"),
    ("high_limit", 68.5, "FAIL high_sample_times_s"),
])
def test_unit_or_lowered_limit_rejects_release(tmp_path, field, value, evidence):
    database = yaml.safe_load((ROOT / "mission_db/v2.yaml").read_text())
    database["parameters"]["RW1_HOUSING_TEMP"][field] = value
    path = tmp_path / "candidate.yaml"
    path.write_text(yaml.safe_dump(database))
    result = run_demo("--database", str(path), "--procedures", "procedures/v2.yaml")
    assert result.returncode == 1, result.stderr or result.stdout
    assert result.stdout.count(evidence) == 3
    assert f"parameters.RW1_HOUSING_TEMP.{field}" in result.stdout
    for number in ("001", "002", "003"):
        assert f"FAIL REQ-RW-TEMP-{number}" in result.stdout
    assert "PASS REQ-RW-PROC-004" in result.stdout


def test_replay_scenario_must_state_expected_unit(tmp_path):
    scenario = yaml.safe_load((ROOT / "scenarios/transient_spike.yaml").read_text())
    scenario["recording"] = str(ROOT / "recordings/transient_spike.csv")
    del scenario["expected"]["unit"]
    path = tmp_path / "no_unit.yaml"
    path.write_text(yaml.safe_dump(scenario))
    result = run_demo("--scenario", str(path))
    assert result.returncode == 2, result.stdout
    assert "Scenario expectations require unit" in result.stderr


def test_reference_check_covers_unassigned_procedures_and_missing_steps(tmp_path):
    package = yaml.safe_load((ROOT / "procedures/v1.yaml").read_text())
    package["procedures"]["PROC-OTHER"] = package["procedures"].pop("PROC-RW-OT-001")
    path = tmp_path / "other.yaml"
    path.write_text(yaml.safe_dump(package))
    result = run_demo(
        "--scenario", "scenarios/procedure_references.yaml",
        "--database", "mission_db/v2.yaml", "--procedures", str(path),
    )
    assert result.returncode == 1, result.stderr
    assert "FAIL PROC-OTHER / Verify wheel temperature | parameter RW1_TEMP is absent" in result.stdout
    assert "FAIL PROC-RW-OT-001 / Verify wheel temperature | required step is missing" in result.stdout


def test_reference_to_existing_but_wrong_channel_fails(tmp_path):
    database = yaml.safe_load((ROOT / "mission_db/v2.yaml").read_text())
    database["parameters"]["RW1_TEMP"] = {"source": "RW1_ELECTRONICS"}
    path = tmp_path / "two_channels.yaml"
    path.write_text(yaml.safe_dump(database))
    result = run_demo("--scenario", "scenarios/procedure_references.yaml", "--database", str(path))
    assert result.returncode == 1, result.stderr
    assert "does not read required recording channel RW1_TEMP" in result.stdout
    assert "set this step's parameter to RW1_HOUSING_TEMP" in result.stdout


@pytest.mark.parametrize("profile", ["transient_spike", "sustained_heating"])
def test_simulator_reproduces_recording(profile):
    path = ROOT / f"recordings/{profile}.csv"
    result = subprocess.run(
        [sys.executable, "-m", "spacecraft_ops.simulator", profile], cwd=ROOT,
        capture_output=True, check=True,
    )
    assert result.stdout == path.read_bytes()
    assert list(simulate(profile)) == read_recording(path)
