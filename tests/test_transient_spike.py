import yaml

from spacecraft_ops.alarms import Sample, TemperatureRule, evaluate

from .cli import ROOT, run_demo


def test_transient_spike_is_recorded_without_opening_alarm():
    result = run_demo("--scenario", "scenarios/transient_spike.yaml")

    assert result.returncode == 0, result.stderr or result.stdout
    assert "PASS high_sample_times_s: expected [2, 3, 4], observed [2, 3, 4]" in result.stdout
    assert "PASS timer_reset_times_s: expected [5], observed [5]" in result.stdout
    assert "PASS alarm_open_times_s: expected [], observed []" in result.stdout
    assert result.stdout.rstrip().endswith("PASS REQ-RW-TEMP-001")


def test_shorter_candidate_persistence_rejects_same_recording(tmp_path):
    database = yaml.safe_load((ROOT / "mission_db/v1.yaml").read_text(encoding="utf-8"))
    database["parameters"]["RW1_TEMP"]["persistence_s"] = 2
    candidate = tmp_path / "short_persistence.yaml"
    candidate.write_text(yaml.safe_dump(database), encoding="utf-8")

    result = run_demo("--database", str(candidate), "--scenario", "scenarios/transient_spike.yaml")

    assert result.returncode == 1, result.stderr or result.stdout
    assert "FAIL alarm_open_times_s: expected [], observed [4]" in result.stdout
    assert "parameters.RW1_TEMP.persistence_s" in result.stdout
    assert result.stdout.rstrip().endswith("FAIL REQ-RW-TEMP-001")


def test_below_limit_sample_restarts_persistence_for_next_excursion():
    rule = TemperatureRule("RW1_TEMP", "degC", high_limit=70.0, persistence_s=2)
    temperatures = [70.0, 71.0, 69.0, 75.0, 74.0, 73.0]
    samples = [Sample(t, "RW1_TEMP", value) for t, value in enumerate(temperatures)]

    observations = evaluate(samples, rule)

    assert [row.high_elapsed_s for row in observations] == [0, 1, None, 0, 1, 2]
    assert [row.sample.time_s for row in observations if row.alarm_opened] == [5]
