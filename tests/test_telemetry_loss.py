import pytest
import yaml

from spacecraft_ops.acceptance import check_clock_readings
from spacecraft_ops.alarms import TemperatureMonitor, TemperatureRule, replay
from spacecraft_ops.telemetry import ClockReading, Sample

from .cli import ROOT, run_demo


SCENARIO = "scenarios/telemetry_loss.yaml"
RULE = TemperatureRule("RW1_TEMP", "degC", high_limit=70, persistence_s=2)


def test_campaign_reports_last_measurement_and_open_alarm_through_dropout():
    result = run_demo()

    assert result.returncode == 0, result.stderr or result.stdout
    assert "Campaign: 4/4 scenarios passed" in result.stdout
    outage = result.stdout.split("REQ-RW-TEMP-003 |", 1)[1]
    assert outage.count("Alarm opened ->") == 1
    assert "PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]" in outage
    table = outage.split("Freshness  Alarm\n", 1)[1].split("\n\n", 1)[0]
    assert [line.split() for line in table.splitlines()] == [
        ["12", "10", "74.5", "2", "FRESH", "OPEN"],
        ["13", "10", "74.5", "3", "STALE", "OPEN"],
        ["20", "10", "74.5", "10", "STALE", "OPEN"],
    ]
    assert "PASS REQ-RW-TEMP-003" in outage


def test_longer_freshness_limit_rejects_candidate(tmp_path):
    database = yaml.safe_load((ROOT / "mission_db/v1.yaml").read_text(encoding="utf-8"))
    database["parameters"]["RW1_TEMP"]["max_age_s"] = 3
    path = tmp_path / "candidate.yaml"
    path.write_text(yaml.safe_dump(database), encoding="utf-8")

    result = run_demo("--database", str(path))

    assert result.returncode == 1, result.stderr or result.stdout
    assert "FAIL clock 13 s freshness: expected STALE, observed FRESH" in result.stdout
    assert "parameters.RW1_TEMP.max_age_s" in result.stdout
    assert "FAIL REQ-RW-TEMP-003" in result.stdout
    assert "Campaign: 3/4 scenarios passed" in result.stdout


def test_clock_check_rejects_loss_of_open_alarm(capsys):
    expected = {13: {"last_sample_s": 10, "last_value": 74.5, "age_s": 3,
                     "freshness": "STALE", "alarm": "OPEN"}}
    cleared = ClockReading(13, Sample(10, "RW1_TEMP", 74.5), max_age_s=2, alarm_open=False)
    assert not check_clock_readings(
        expected, [cleared], "parameters.RW1_TEMP", ROOT / "recordings/sustained_heating.csv"
    )
    assert "FAIL clock 13 s alarm: expected OPEN, observed CLEAR" in capsys.readouterr().out


@pytest.mark.parametrize(("field", "wanted"), [("last_sample_s", 9), ("last_value", 74.0), ("age_s", 4)])
def test_clock_check_rejects_wrong_last_measurement(field, wanted):
    expected = {"last_sample_s": 10, "last_value": 74.5, "age_s": 3, "freshness": "STALE", "alarm": "OPEN"}
    reading = ClockReading(13, Sample(10, "RW1_TEMP", 74.5), max_age_s=2, alarm_open=True)
    path = ROOT / "recordings/sustained_heating.csv"
    assert check_clock_readings({13: expected}, [reading], "rule", path)
    assert not check_clock_readings({13: expected | {field: wanted}}, [reading], "rule", path)
    # A scheduled check whose clock tick never ran must not pass unnoticed.
    assert not check_clock_readings({13: expected, 20: expected}, [reading], "rule", path)


def test_clock_advances_in_recording_with_no_packets(tmp_path):
    (tmp_path / "empty.csv").write_text("time_s,parameter,value\n", encoding="utf-8")
    scenario = {
        "requirement": "TEST-NO-PACKETS", "description": "Check the clock before first contact.",
        "recording": "empty.csv", "parameter": "RW1_TEMP", "clock_ticks_s": [0, 20],
        "expected": {
            "unit": "degC", "high_sample_times_s": [], "timer_reset_times_s": [], "alarm_open_times_s": [],
            "clock_checks": {
                t: {"last_sample_s": None, "last_value": None, "age_s": None,
                    "freshness": "NO_DATA", "alarm": "CLEAR"} for t in (0, 20)
            },
        },
    }
    path = tmp_path / "no_packets.yaml"
    path.write_text(yaml.safe_dump(scenario), encoding="utf-8")

    result = run_demo("--scenario", str(path))

    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.count("NO_DATA    CLEAR") == 2
    assert "PASS TEST-NO-PACKETS" in result.stdout


def test_packet_order_and_recovery_on_the_test_clock():
    temperatures = [(1, 70), (2, 71), (3, 72), (12, 75), (13, 69)]
    samples = [Sample(t, "RW1_TEMP", value) for t, value in temperatures]
    packets, readings = replay(samples, RULE, max_age_s=2, clock_ticks_s=[0, 3, 11, 12, 13])

    assert [row.sample.time_s for row in packets if row.alarm_opened] == [3]
    assert packets[3].high_elapsed_s == 0
    assert [(r.age_s, r.freshness, r.alarm_open) for r in readings] == [
        (None, "NO_DATA", False), (0, "FRESH", True), (8, "STALE", True),
        (0, "FRESH", True), (0, "FRESH", False),
    ]


def test_pending_timer_restarts_after_a_stale_gap():
    monitor = TemperatureMonitor(RULE, max_age_s=2)
    monitor.receive(Sample(0, "RW1_TEMP", 71))
    assert not monitor.advance_to(10).alarm_open
    resumed = monitor.receive(Sample(11, "RW1_TEMP", 73))
    assert resumed.high_elapsed_s == 0
    assert not resumed.alarm_open
    assert monitor.receive(Sample(13, "RW1_TEMP", 74)).alarm_opened


def test_rejected_measurement_cannot_refresh_telemetry_or_clear_alarm():
    monitor = TemperatureMonitor(RULE, max_age_s=2)
    monitor.receive(Sample(0, "RW1_TEMP", 71))
    last_valid = Sample(2, "RW1_TEMP", 73)
    monitor.receive(last_valid)
    with pytest.raises(ValueError, match="Non-finite measurement"):
        monitor.receive(Sample(8, "RW1_TEMP", float("nan")))
    reading = monitor.advance_to(9)
    assert reading.last_sample == last_valid
    assert (reading.age_s, reading.freshness, reading.alarm_open) == (7, "STALE", True)
