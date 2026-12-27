import subprocess
import sys

import pytest
import yaml

from .cli import ROOT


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
    assert "REVIEW PROC-RW-OT-001 | the RW1_TEMP alarm that opened it was removed" in result.stdout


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
