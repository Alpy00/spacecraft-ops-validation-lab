"""Malformed files must be input errors (exit code 2), never a requirement failure (exit code 1)."""

import shutil
import subprocess
import sys

import pytest

from spacecraft_ops.alarms import TemperatureMonitor, TemperatureRule, replay
from spacecraft_ops.campaign import read_recording
from spacecraft_ops.telemetry import Sample, exact

from .cli import ROOT, run_demo


V1 = (ROOT / "mission_db/v1.yaml").read_text(encoding="utf-8")
PROCEDURES = (ROOT / "procedures/v1.yaml").read_text(encoding="utf-8")
REFERENCES = (ROOT / "scenarios/procedure_references.yaml").read_text(encoding="utf-8")
LOSS = (ROOT / "scenarios/telemetry_loss.yaml").read_text(encoding="utf-8").replace("..", str(ROOT))
SCENARIO = (ROOT / "scenarios/transient_spike.yaml").read_text(encoding="utf-8").replace("..", str(ROOT))
RULE = TemperatureRule("RW1_TEMP", "degC", high_limit=70, persistence_s=2)


MALFORMED = [
    ("--scenario", "", "expected a YAML mapping"),
    ("--scenario", "- a\n", "expected a YAML mapping"),
    ("--scenario", "[" * 3000, "nested too deeply"),
    ("--scenario", "a: [", "input.yaml"),
    ("--scenario", "description: x\n", "missing requirement, expected"),
    ("--scenario", SCENARIO.replace("recording:", "record:"), "needs a parameter and a recording"),
    ("--scenario", SCENARIO + "kind: other\n", "Unknown scenario kind"),
    ("--scenario", SCENARIO + "  alarm_open_window_s: [7, 8]\n", "Scenario expectations require"),
    ("--scenario", SCENARIO.replace("alarm_open_times_s: []", "alarm_open_window_s: [8, 7]"), "two ordered"),
    ("--scenario", LOSS.split("  clock_checks:")[0], "require a nonempty expected.clock_checks"),
    ("--scenario", LOSS.replace("age_s: 2, ", ""), "Invalid expected.clock_checks entry at 12"),
    ("--scenario", REFERENCES.replace("unresolved_references: []", "unresolved_references: [x]"), "unresolved_references: []"),
    ("--scenario", REFERENCES.split("  required_step_channels:")[0], "required_step_channels must specify"),
    ("--database", V1.replace("version: v1", ""), "missing version"),
    ("--database", V1.replace("high_limit: 70.0", "high_limit: 95.0\n    high_limit: 70.0"), "duplicate key 'high_limit'"),
    ("--database", V1.replace("70.0", "1:10"), "'1:10' must be a plain decimal number"),
    ("--database", V1.replace("persistence_s: 5", "persistence_s: 010"), "'010' must be a plain decimal number"),
    ("--database", V1.replace("70.0", ".inf"), "must be a plain decimal number"),
    ("--database", V1.replace("70.0", "1.0e+999"), "high_limit must be a finite number"),
    ("--database", V1.replace("70.0", "1" + "0" * 400), "Input error"),
    ("--database", V1.replace("unit: degC", "unit: 5"), "unit must name the engineering unit"),
    ("--database", V1.replace("persistence_s: 5", "persistence_s: 0"), "persistence_s must be a positive integer"),
    ("--database", V1.replace("on_alarm_open:", "  OTHER: {source: RW1_TEMP}\non_alarm_open:"), "Ambiguous recording channel"),
    ("--database", V1.replace("RW1_TEMP: PROC-RW-OT-001", "RW1_TEMP: 5"), "on_alarm_open must map"),
    ("--procedures", PROCEDURES.replace("instruction:", "text:"), "needs a name, parameter and instruction"),
    ("--procedures", PROCEDURES.replace("title:", "name:"), "needs a title and a list of steps"),
    ("--procedures", PROCEDURES + PROCEDURES.split("steps:\n")[1], "Duplicate step name"),
]


@pytest.mark.parametrize(("option", "text", "message"), MALFORMED, ids=[case[2] for case in MALFORMED])
def test_malformed_file_is_an_input_error(tmp_path, option, text, message):
    path = tmp_path / "input.yaml"
    path.write_text(text, encoding="utf-8")
    result = run_demo(option, str(path))
    assert result.returncode == 2, result.stdout + result.stderr
    assert message in result.stderr
    assert "Traceback" not in result.stderr


def test_database_without_the_channel_fails_and_the_campaign_continues(tmp_path):
    path = tmp_path / "speed.yaml"
    path.write_text("version: z\nparameters: {RW1_SPEED: {}}\n")
    result = run_demo("--database", str(path))
    assert result.returncode == 1, result.stderr
    assert result.stdout.count("reads recording channel RW1_TEMP") == 3
    assert "Campaign: 0/4 scenarios passed" in result.stdout


def test_database_without_a_freshness_limit_fails_the_telemetry_loss_requirement(tmp_path):
    path = tmp_path / "no_age.yaml"
    path.write_text(V1.replace("    max_age_s: 2\n", ""))
    result = run_demo("--database", str(path))
    assert result.returncode == 1, result.stderr
    assert "FAIL freshness" in result.stdout
    assert "FAIL REQ-RW-TEMP-003" in result.stdout
    assert "Campaign: 3/4 scenarios passed" in result.stdout


def test_expected_clock_checks_without_scheduled_ticks_fail(tmp_path):
    path = tmp_path / "no_ticks.yaml"
    path.write_text(LOSS.replace("clock_ticks_s: [12, 13, 20]\n", ""))
    result = run_demo("--scenario", str(path))
    assert result.returncode == 1, result.stderr
    assert "FAIL clock_ticks_s: expected [12, 13, 20], observed []" in result.stdout


def test_demo_fails_when_a_release_gets_an_unexpected_verdict(tmp_path):
    for folder in ("spacecraft_ops", "mission_db", "procedures", "recordings", "scenarios"):
        shutil.copytree(ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "procedures/v2.yaml").write_text(PROCEDURES)
    result = subprocess.run(
        [sys.executable, "-m", "spacecraft_ops.demo"], cwd=tmp_path, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 1
    assert "Unexpected campaign result for v2/v2" in result.stderr


def test_demo_reports_an_unwritable_path_as_an_input_error(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "spacecraft_ops.demo", "--report", str(tmp_path / "missing/report.md")],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 2
    assert "Input error" in result.stderr


@pytest.mark.parametrize("text", [
    "time,parameter,value\n0,RW1_TEMP,60\n",
    "time_s,parameter,value\n0,RW1_TEMP\n",
    "time_s,parameter,value\n0,RW1_TEMP,60,1\n",
    "time_s,parameter,value\n1_0,RW1_TEMP,60\n",
    "time_s,parameter,value\n0,RW1_TEMP,7_0.0\n",
    "time_s,parameter,value\n\u0663,RW1_TEMP,60\n",
    "time_s,parameter,value\n0,RW1_TEMP,nan\n",
], ids=["header", "two-fields", "four-fields", "underscore-time", "underscore-value", "other-digits", "nan"])
def test_malformed_recording_is_rejected(tmp_path, text):
    path = tmp_path / "recording.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="recording.csv"):
        read_recording(path)


@pytest.mark.parametrize(("sample", "message"), [
    (Sample(9, "RW2_TEMP", 60.0), "Expected RW1_TEMP, received RW2_TEMP"),
    (Sample(5, "RW1_TEMP", 60.0), "strictly increasing"),
    (Sample(7, "RW1_TEMP", 60.0), "cannot go backwards"),
])
def test_monitor_rejects_invalid_packets(sample, message):
    monitor = TemperatureMonitor(RULE, max_age_s=2)
    monitor.receive(Sample(5, "RW1_TEMP", 71.0))
    monitor.advance_to(8)
    with pytest.raises(ValueError, match=message):
        monitor.receive(sample)


def test_negative_time_and_clock_going_backwards_are_rejected():
    monitor = TemperatureMonitor(RULE, max_age_s=2)
    with pytest.raises(ValueError, match="nonnegative"):
        monitor.receive(Sample(-1, "RW1_TEMP", 60.0))
    monitor.receive(Sample(5, "RW1_TEMP", 60.0))
    with pytest.raises(ValueError, match="backwards"):
        monitor.advance_to(4)
    with pytest.raises(ValueError, match="max_age_s"):
        TemperatureMonitor(RULE).advance_to(1)


@pytest.mark.parametrize("ticks", [[-1], [1.5], [3, 3], [4, 3]])
def test_invalid_clock_ticks_are_rejected(ticks):
    with pytest.raises(ValueError, match="clock_ticks_s"):
        replay([Sample(0, "RW1_TEMP", 60.0)], RULE, max_age_s=2, clock_ticks_s=ticks)


def test_empty_recording_without_clock_ticks_is_rejected():
    with pytest.raises(ValueError, match="no samples"):
        replay([], RULE)


def test_limit_just_below_70_is_printed_exactly(tmp_path):
    path = tmp_path / "near.yaml"
    path.write_text(V1.replace("70.0", "69.9999999"))
    assert "Rule: RW1_TEMP >= 69.9999999 degC for 5 s" in run_demo("--database", str(path)).stdout
    assert [exact(value) for value in (70, 70.0, 69.9, -2147483648.0)] == ["70", "70", "69.9", "-2147483648"]


def test_report_says_when_an_open_alarm_clears(tmp_path):
    rows = [f"{t},RW1_TEMP,71" for t in range(6)] + ["6,RW1_TEMP,69"]
    (tmp_path / "clear.csv").write_text("\n".join(["time_s,parameter,value", *rows]))
    (tmp_path / "clear.yaml").write_text(
        "requirement: TEST\ndescription: x\nparameter: RW1_TEMP\nrecording: clear.csv\nexpected:\n"
        "  {unit: degC, high_sample_times_s: [0, 1, 2, 3, 4, 5], timer_reset_times_s: [6], alarm_open_times_s: [5]}\n"
    )
    result = run_demo("--scenario", str(tmp_path / "clear.yaml"))
    assert result.returncode == 0, result.stderr
    assert "CLEAR   Alarm cleared, timer reset" in result.stdout
