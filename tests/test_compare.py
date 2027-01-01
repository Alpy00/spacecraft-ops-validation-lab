import subprocess
import sys

import pytest
import yaml

from .cli import ROOT, run_demo


V1, V2 = "mission_db/v1.yaml", "mission_db/v2.yaml"
STEP = "PROC-RW-OT-001 / Verify wheel temperature"


def compare(*args):
    return subprocess.run(
        [sys.executable, "-m", "spacecraft_ops.compare", *map(str, args)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )


@pytest.fixture
def candidate(tmp_path):
    """Write an edited copy of a repository YAML file."""
    def write(source, edit):
        document = yaml.safe_load((ROOT / source).read_text())
        edit(document)
        path = tmp_path / source.replace("/", "_")
        path.write_text(yaml.safe_dump(document))
        return path
    return write


def test_rename_breaks_the_old_procedure_step():
    result = compare(V1, V2)
    assert result.returncode == 1, result.stderr
    assert "Mission database v1 -> v2 | Procedure package v1" in result.stdout
    assert "RW1_TEMP -> RW1_HOUSING_TEMP | renamed, still reads channel RW1_TEMP\n" in result.stdout
    assert f"BROKEN {STEP} | use RW1_HOUSING_TEMP instead of RW1_TEMP\n" in result.stdout
    assert "Parameters changed: 1 | Broken: 1 | To review: 0" in result.stdout


@pytest.mark.parametrize(("new", "procedures", "changed"), [
    (V1, "procedures/v1.yaml", 0),
    (V2, "procedures/v2.yaml", 1),
], ids=["same-database", "updated-procedures"])
def test_nothing_affected(new, procedures, changed):
    result = compare(V1, new, "--procedures", procedures)
    assert result.returncode == 0, result.stdout
    assert "Affected procedures\n  none\n" in result.stdout
    assert f"Parameters changed: {changed} | Broken: 0 | To review: 0" in result.stdout


def test_changed_definition_asks_for_review_without_breaking(candidate):
    path = candidate(V1, lambda db: db["parameters"]["RW1_TEMP"].update(high_limit=69.95, unit="K"))
    result = compare(V1, path)
    assert result.returncode == 0, result.stderr
    details = "unit degC -> K; high_limit 70.0 -> 69.95"
    assert f"  RW1_TEMP | {details}\n" in result.stdout
    assert f"REVIEW {STEP} | reads RW1_TEMP: {details}\n" in result.stdout
    assert f"REVIEW PROC-RW-OT-001 | opened by the RW1_TEMP alarm: {details}\n" in result.stdout
    assert "Broken: 0 | To review: 2" in result.stdout


def test_rename_and_limit_change_are_reported_together(candidate):
    path = candidate(V2, lambda db: db["parameters"]["RW1_HOUSING_TEMP"].update(high_limit=65.0))
    result = compare(V1, path)
    assert result.returncode == 1
    assert "renamed, still reads channel RW1_TEMP; high_limit 70.0 -> 65.0" in result.stdout
    assert f"BROKEN {STEP} | use RW1_HOUSING_TEMP instead of RW1_TEMP; high_limit 70.0 -> 65.0" in result.stdout


def test_old_mnemonic_reused_for_another_channel(candidate):
    path = candidate(V2, lambda db: db["parameters"].update(RW1_TEMP={"source": "RW1_ELECTRONICS"}))
    result = compare(V1, path)
    assert result.returncode == 1
    assert "RW1_TEMP | added, reads channel RW1_ELECTRONICS" in result.stdout
    assert "use RW1_HOUSING_TEMP instead of RW1_TEMP. RW1_TEMP now reads channel RW1_ELECTRONICS" in result.stdout


def test_removed_parameter(candidate):
    def remove(database):
        database["parameters"] = {"RW1_SPEED": {"source": "RW1_SPEED"}}
        database["on_alarm_open"] = {}
    result = compare(V1, candidate(V1, remove))
    assert result.returncode == 1
    assert "RW1_TEMP | removed, read channel RW1_TEMP" in result.stdout
    assert "RW1_SPEED | added, reads channel RW1_SPEED" in result.stdout
    assert f"BROKEN {STEP} | RW1_TEMP was removed" in result.stdout
    assert "BROKEN PROC-RW-OT-001 | the RW1_TEMP alarm that opened it was removed" in result.stdout


def test_rename_that_forgets_the_alarm_procedure(candidate):
    path = candidate(V2, lambda db: db.update(on_alarm_open={"RW1_TEMP": "PROC-RW-OT-001"}))
    result = compare(V1, path, "--procedures", "procedures/v2.yaml")
    assert result.returncode == 1
    assert "alarm procedure PROC-RW-OT-001 -> none" in result.stdout
    assert (
        "BROKEN PROC-RW-OT-001 | the RW1_HOUSING_TEMP alarm no longer opens it, "
        "on_alarm_open still lists RW1_TEMP"
    ) in result.stdout


@pytest.mark.parametrize(("in_package", "exit_code", "finding"), [
    (False, 1, "BROKEN PROC-NEW | opened by the RW1_TEMP alarm but missing from the package"),
    (True, 0, "REVIEW PROC-NEW | now opened by the RW1_TEMP alarm"),
])
def test_alarm_opens_a_different_procedure(candidate, in_package, exit_code, finding):
    database = candidate(V1, lambda db: db.update(on_alarm_open={"RW1_TEMP": "PROC-NEW"}))
    package = candidate("procedures/v1.yaml", lambda document: document["procedures"].update(
        {"PROC-NEW": {"title": "New", "steps": []}} if in_package else {}
    ))
    result = compare(V1, database, "--procedures", package)
    assert result.returncode == exit_code, result.stderr
    assert finding in result.stdout
    assert "REVIEW PROC-RW-OT-001 | the RW1_TEMP alarm now opens PROC-NEW instead" in result.stdout


def test_step_unknown_to_both_databases(candidate):
    def misspell(document):
        document["procedures"]["PROC-RW-OT-001"]["steps"][0]["parameter"] = "RW1_TMP"
    result = compare(V1, V2, "--procedures", candidate("procedures/v1.yaml", misspell))
    assert result.returncode == 1
    assert f"BROKEN {STEP} | RW1_TMP is in neither database" in result.stdout


@pytest.mark.parametrize("path", ["mission_db/missing.yaml", "mission_db/scos2000", "recordings/transient_spike.csv"])
def test_unreadable_database_is_an_input_error(path):
    result = compare(V1, path)
    assert result.returncode == 2, result.stdout
    assert "Input error" in result.stderr


def set_rule(**values):
    return lambda database: database["parameters"]["RW1_TEMP"].update(values)


@pytest.mark.parametrize(("edit", "change", "problem"), [
    (lambda db: db["parameters"]["RW1_TEMP"].pop("high_limit"), "high_limit 70.0 -> none", "missing high_limit"),
    (set_rule(high_limit="70.0"), "high_limit 70.0 -> '70.0'", "high_limit must be a finite number"),
    (set_rule(persistence_s=5.0), "persistence_s 5 -> 5.0", "persistence_s must be a positive integer"),
    (set_rule(max_age_s=-1), "max_age_s 2 -> -1", "max_age_s must be a nonnegative integer"),
    (set_rule(low_limit=0), "low_limit none -> 0", "unknown low_limit"),
], ids=["missing", "text", "float-seconds", "negative-age", "unknown-field"])
def test_alarm_that_the_campaign_cannot_run_is_broken(candidate, edit, change, problem):
    path = candidate(V1, edit)
    result = compare(V1, path)
    assert result.returncode == 1, result.stderr
    assert f"RW1_TEMP | {change}" in result.stdout
    assert "BROKEN PROC-RW-OT-001 | the RW1_TEMP alarm cannot run, parameters.RW1_TEMP: " + problem in result.stdout
    campaign = run_demo("--database", str(path))
    assert campaign.returncode == 2
    assert problem in campaign.stderr


@pytest.mark.parametrize("new", [V1, V2])
def test_alarm_procedure_missing_from_the_package_is_broken(tmp_path, new):
    package = tmp_path / "empty.yaml"
    package.write_text("version: empty\nprocedures: {}\n")
    result = compare(V1, new, "--procedures", package)
    assert result.returncode == 1, result.stdout
    assert "BROKEN PROC-RW-OT-001 | opened by the RW1_" in result.stdout
    assert "missing from the package" in result.stdout


def test_removed_channel_with_a_leftover_binding(candidate):
    path = candidate(V1, lambda db: db.update(parameters={"RW1_SPEED": {}}))
    result = compare(V1, path)
    assert "BROKEN PROC-RW-OT-001 | the RW1_TEMP alarm that opened it was removed, " \
        "on_alarm_open still lists RW1_TEMP" in result.stdout


def test_updated_steps_are_checked_against_the_new_database(candidate):
    def edit(database):
        database["parameters"]["RW1_HOUSING_TEMP"]["high_limit"] = 65.0
        database["parameters"]["RW2_TEMP"] = {}
    def add_step(document):
        document["procedures"]["PROC-RW-OT-001"]["steps"].append(
            {"name": "Compare wheel 2", "parameter": "RW2_TEMP", "instruction": "Record it."}
        )
    result = compare(V1, candidate(V2, edit), "--procedures", candidate("procedures/v2.yaml", add_step))
    assert result.returncode == 0, result.stdout
    assert f"REVIEW {STEP} | reads RW1_HOUSING_TEMP: high_limit 70.0 -> 65.0" in result.stdout
    assert "REVIEW PROC-RW-OT-001 / Compare wheel 2 | reads RW2_TEMP, which is new: channel RW2_TEMP" in result.stdout


def test_spelling_out_the_default_channel_is_not_a_change(candidate):
    result = compare(V1, candidate(V1, lambda db: db["parameters"]["RW1_TEMP"].pop("source")))
    assert "Parameters changed: 0" in result.stdout


def test_lost_binding_does_not_claim_a_leftover_one(candidate):
    result = compare(V1, candidate(V2, lambda db: db.update(on_alarm_open={})))
    assert "the RW1_HOUSING_TEMP alarm no longer opens it\n" in result.stdout


def test_broken_alarm_is_listed_first_and_only_once(candidate):
    package = candidate("procedures/v1.yaml", lambda document: document["procedures"].update(
        {"PROC-A": document["procedures"].pop("PROC-RW-OT-001")}
    ))
    result = compare(V1, candidate(V1, set_rule(high_limit=60.0)), "--procedures", package)
    statuses = [line.split()[:2] for line in result.stdout.splitlines() if line.startswith("  ") and "PROC" in line]
    assert statuses == [["BROKEN", "PROC-RW-OT-001"], ["REVIEW", "PROC-A"]]
