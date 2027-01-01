import pytest
import yaml

from spacecraft_ops.acceptance import check_expectations
from spacecraft_ops.alarms import Observation, Sample

from .cli import ROOT, run_demo


SCENARIO = "scenarios/sustained_heating.yaml"


def test_campaign_reports_one_opening_and_its_procedure():
    result = run_demo("--scenario", "scenarios/transient_spike.yaml", "--scenario", SCENARIO)

    assert result.returncode == 0, result.stderr or result.stdout
    assert "PASS REQ-RW-TEMP-001" in result.stdout
    assert "PASS REQ-RW-TEMP-002" in result.stdout
    assert "Campaign: 2/2 scenarios passed" in result.stdout
    assert "PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]" in result.stdout
    assert result.stdout.count("Alarm opened -> PROC-RW-OT-001") == 1
    assert "Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature" in result.stdout
    assert "Verify wheel temperature [RW1_TEMP]" in result.stdout

    open_rows = [line.split() for line in result.stdout.splitlines() if "  OPEN " in line]
    assert [(int(row[0]), float(row[1])) for row in open_rows] == [
        (7, 75.5), (8, 76.0), (9, 75.0), (10, 74.5)
    ]


@pytest.mark.parametrize(
    ("persistence_s", "opening_s", "exit_code"),
    [(4, 6, 1), (6, 8, 0), (7, 9, 1)],
    ids=["too-early", "upper-bound-included", "too-late"],
)
def test_opening_window_bounds(tmp_path, persistence_s, opening_s, exit_code):
    database = yaml.safe_load((ROOT / "mission_db/v1.yaml").read_text(encoding="utf-8"))
    database["parameters"]["RW1_TEMP"]["persistence_s"] = persistence_s
    candidate = tmp_path / "candidate.yaml"
    candidate.write_text(yaml.safe_dump(database), encoding="utf-8")

    result = run_demo("--database", str(candidate), "--scenario", SCENARIO)

    assert result.returncode == exit_code, result.stderr or result.stdout
    assert f"expected one opening in [7, 8], observed [{opening_s}]" in result.stdout
    if exit_code == 1:
        assert "parameters.RW1_TEMP.persistence_s" in result.stdout


def test_campaign_rejects_missing_procedure_and_finishes_remaining_scenario(tmp_path):
    candidate = tmp_path / "empty_procedures.yaml"
    candidate.write_text("version: empty\nprocedures: {}\n", encoding="utf-8")

    result = run_demo(
        "--procedures", str(candidate), "--scenario", SCENARIO,
        "--scenario", "scenarios/transient_spike.yaml",
    )

    assert result.returncode == 1, result.stderr or result.stdout
    assert "PASS alarm_open_window_s" in result.stdout
    assert "Alarm opened -> unresolved procedure (PROC-RW-OT-001)" in result.stdout
    assert "FAIL procedure_on_open" in result.stdout
    assert "on_alarm_open.RW1_TEMP" in result.stdout
    assert str(candidate) in result.stdout
    assert "FAIL REQ-RW-TEMP-002" in result.stdout
    assert "PASS REQ-RW-TEMP-001" in result.stdout
    assert "Campaign: 1/2 scenarios passed" in result.stdout


def test_latest_accepted_opening_passes_the_whole_campaign(tmp_path):
    """Sustained heating and telemetry loss share one recording, so they must accept the same openings."""
    candidate = tmp_path / "candidate.yaml"
    text = (ROOT / "mission_db/v1.yaml").read_text(encoding="utf-8")
    candidate.write_text(text.replace("persistence_s: 5", "persistence_s: 6"), encoding="utf-8")
    result = run_demo("--database", str(candidate))
    assert result.returncode == 0, result.stdout
    assert result.stdout.count("expected one opening in [7, 8], observed [8]") == 2


def test_wrong_timer_reset_fails(capsys):
    expected = {"unit": "degC", "high_sample_times_s": [], "timer_reset_times_s": [], "alarm_open_times_s": []}
    observations = [Observation(Sample(5, "RW1_TEMP", 64.0), None, timer_reset=True)]
    assert not check_expectations(
        expected, observations, [], rule_path="rule", recording_path=ROOT, procedure_hint="", unit="degC",
    )
    assert "FAIL timer_reset_times_s: expected [], observed [5]" in capsys.readouterr().out


def test_two_openings_inside_window_fail_timing_check(capsys):
    expected = {
        "unit": "degC",
        "high_sample_times_s": [7, 8],
        "timer_reset_times_s": [],
        "alarm_open_window_s": [7, 8],
    }
    duplicated = [
        Observation(Sample(t, "RW1_TEMP", 75.5), t - 2, alarm_opened=True, alarm_open=True)
        for t in (7, 8)
    ]

    passed = check_expectations(
        expected, duplicated, ["PROC-RW-OT-001", "PROC-RW-OT-001"],
        rule_path="parameters.RW1_TEMP", recording_path=ROOT / "recordings/sustained_heating.csv",
        procedure_hint="on_alarm_open.RW1_TEMP", unit="degC",
    )

    assert not passed
    assert "FAIL alarm_open_window_s: expected one opening in [7, 8], observed [7, 8]" in capsys.readouterr().out
