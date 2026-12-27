import shutil
import subprocess
import sys

import pytest
import yaml

from spacecraft_ops.scos2000 import LimitCheck, read_database

from .cli import ROOT


SAMPLE = ROOT / "mission_db/scos2000"


def list_parameters(*args):
    return subprocess.run(
        [sys.executable, "-m", "spacecraft_ops.scos2000", *map(str, args)],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )


@pytest.fixture
def folder(tmp_path):
    return shutil.copytree(SAMPLE, tmp_path / "database")


def replace(folder, table, old, new):
    path = folder / f"{table}.dat"
    text = path.read_text(encoding="ascii")
    assert text.count(old) == 1, f"{old!r} must occur once in {table}.dat"
    path.write_text(text.replace(old, new), encoding="ascii")


def test_sample_lists_parameters_and_agrees_with_v1_database():
    speed, temperature = read_database(SAMPLE)
    assert (speed.name, speed.unit, speed.consecutive_samples) == ("RW1_SPD", "rpm", 3)
    assert speed.checks == (LimitCheck("soft", -4000, 4000),)
    assert temperature.checks == (LimitCheck("soft", -10, 70), LimitCheck("hard", -20, 80))
    assert temperature.consecutive_samples == 5

    v1 = yaml.safe_load((ROOT / "mission_db/v1.yaml").read_text())["parameters"][temperature.name]
    assert (temperature.unit, temperature.checks[0].high) == (v1["unit"], v1["high_limit"])

    result = list_parameters()
    assert result.returncode == 0, result.stderr
    rows = [line.split()[:6] for line in result.stdout.splitlines()[2:]]
    assert rows == [
        ["RW1_SPD", "rpm", "3", "soft", "-4000", "4000"],
        ["RW1_TEMP", "degC", "5", "soft", "-10", "70"],
        ["RW1_TEMP", "degC", "5", "hard", "-20", "80"],
    ]


def test_v2_mnemonic_is_too_long_and_every_occurrence_is_reported(folder):
    for path in folder.iterdir():
        path.write_text(path.read_text().replace("RW1_TEMP", "RW1_HOUSING_TEMP"))
    result = list_parameters(folder)
    assert result.returncode == 2, result.stdout
    assert result.stderr.count("has 16 characters and the limit is 8") == 4
    for location in ("pcf.dat line 2: PCF_NAME", "ocf.dat line 2: OCF_NAME",
                     "ocp.dat line 2: OCP_NAME", "ocp.dat line 3: OCP_NAME"):
        assert location in result.stderr
    assert "would truncate it to 'RW1_HOUS'" in result.stderr


@pytest.mark.parametrize(("table", "old", "new", "message"), [
    ("ocf", "RW1_TEMP\t5\t2\tU\tR", "RW1_TEMP\t5\t2\tU", "ocf.dat line 2: expected 5 tab-separated fields, found 4"),
    ("ocf", "RW1_TEMP\t5", "RW1_TEMP\t", "OCF_NBCHCK is mandatory"),
    ("ocf", "RW1_TEMP\t5", "RW1_TEMP\t05", "OCF_NBCHCK '05' must be a decimal integer"),
    ("ocf", "RW1_TEMP\t5", "RW1_TEMP\t0", "OCF_NBCHCK must be at least 1"),
    ("ocf", "RW1_TEMP\t5\t2", "RW1_TEMP\t5\t1", "OCF_NBOOL is 1, ocp.dat has 2 for RW1_TEMP"),
    ("ocf", "RW1_TEMP\t5\t2\tU", "RW1_TEMP\t5\t2\tC", "OCF_INTER must be U"),
    ("ocf", "U\tR", "U\tI", "OCF_CODIN I does not fit PCF_PTC 5"),
    ("ocf", "RW1_TEMP", "RW9_TEMP", "RW9_TEMP has no record in pcf.dat"),
    ("ocf", "RW1_TEMP", "RW1_SPD", "duplicate OCF_NAME RW1_SPD"),
    ("ocp", "RW1_SPD", "RW0_SPD", "RW0_SPD has no record in ocf.dat"),
    ("ocp", "RW1_TEMP\t2", "RW1_TEMP\t1", "unique and sorted by OCP_NAME and OCP_POS"),
    ("ocp", "2\tH", "2\tD", "found ['S', 'D']"),
    ("ocp", "-10.0\t70.0", "75.0\t70.0", "low limit 75 is above high limit 70"),
    ("ocp", "-10.0\t70.0", "\t70.0", "must both be numbers of type R"),
    ("ocp", "-4000\t4000", "-4000\t4000.5", "must both be numbers of type I"),
    ("ocp", "80.0\t\t1", "80.0\tRW1_SPD\t1", "conditional checks (OCP_RLCHK) are not supported"),
    ("pcf", "N\tR\t\t\tN\t1", "S\tR\tTXF1\t\tN\t1", "only numerical telemetry"),
    ("pcf", "N\tR\t\t\tN\t1", "N\tR\tCAL1\t\tN\t1", "PCF_CURTX calibrations"),
])
def test_inconsistent_tables_are_rejected(folder, table, old, new, message):
    replace(folder, table, old, new)
    with pytest.raises(ValueError) as error:
        read_database(folder)
    assert message in str(error.value)


def test_mission_specific_fields_and_unmonitored_parameters_are_accepted(folder):
    replace(folder, "pcf", "Wheel 1 speed", "")
    path = folder / "pcf.dat"
    first, second = path.read_text().splitlines()
    extra = second.replace("RW1_TEMP", "RW2_TEMP")
    path.write_text(f"{first}\tmission note\n{second}\n{extra}\n")
    parameters = read_database(folder)
    assert [parameter.name for parameter in parameters] == ["RW1_SPD", "RW1_TEMP", "RW2_TEMP"]
    assert (parameters[2].consecutive_samples, parameters[2].checks) == (None, ())


def test_missing_table_is_an_input_error(folder):
    (folder / "ocp.dat").unlink()
    result = list_parameters(folder)
    assert result.returncode == 2
    assert "ocp.dat" in result.stderr
