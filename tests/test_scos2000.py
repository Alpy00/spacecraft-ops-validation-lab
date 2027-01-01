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
    # Six samples, one second apart, span the five seconds that v1 requires.
    assert temperature.consecutive_samples == 6

    v1 = yaml.safe_load((ROOT / "mission_db/v1.yaml").read_text())["parameters"][temperature.name]
    assert (temperature.unit, temperature.checks[0].high) == (v1["unit"], v1["high_limit"])
    assert temperature.consecutive_samples - 1 == v1["persistence_s"]

    result = list_parameters()
    assert result.returncode == 0, result.stderr
    rows = [line.split()[:6] for line in result.stdout.splitlines()[2:]]
    assert rows == [
        ["RW1_SPD", "rpm", "3", "soft", "-4000", "4000"],
        ["RW1_TEMP", "degC", "6", "soft", "-10", "70"],
        ["RW1_TEMP", "degC", "6", "hard", "-20", "80"],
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
    ("ocf", "RW1_TEMP\t6\t2\tU\tR", "RW1_TEMP\t6\t2\tU", "ocf.dat line 2: expected at least 5 tab-separated fields, found 4"),
    ("ocf", "RW1_TEMP\t6", "RW1_TEMP\t", "OCF_NBCHCK is mandatory"),
    ("ocf", "RW1_TEMP\t6", "RW1_TEMP\t05", "OCF_NBCHCK '05' must be a decimal integer"),
    ("ocf", "RW1_TEMP\t6", "RW1_TEMP\t0", "OCF_NBCHCK 0 is outside 1 to 99"),
    ("ocf", "RW1_TEMP\t6\t2", "RW1_TEMP\t6\t1", "OCF_NBOOL is 1, ocp.dat has 2 for RW1_TEMP"),
    ("ocf", "RW1_TEMP\t6\t2\tU", "RW1_TEMP\t6\t2\tC", "OCF_INTER must be U"),
    ("ocf", "U\tR", "U\tI", "OCF_CODIN I does not fit PCF_PTC 5"),
    ("ocf", "RW1_TEMP", "RW9_TEMP", "RW9_TEMP has no record in pcf.dat"),
    ("ocf", "RW1_TEMP", "RW1_SPD", "duplicate OCF_NAME RW1_SPD"),
    ("ocp", "RW1_SPD", "RW0_SPD", "RW0_SPD has no record in ocf.dat"),
    ("ocp", "RW1_TEMP\t2", "RW1_TEMP\t1", "ocp.dat line 3: records must be unique and sorted"),
    ("ocp", "2\tH", "2\tD", "found ['S', 'D']"),
    ("ocp", "-10.0\t70.0", "75.0\t70.0", "low limit 75 is above high limit 70"),
    ("ocp", "-10.0\t70.0", "\t70.0", "must both be numbers of type R"),
    ("ocp", "-4000\t4000", "-4000\t4000.5", "must both be numbers of type I"),
    ("ocp", "80.0\t\t1", "80.0\tRW1_SPD\t1", "conditional checks (OCP_RLCHK) are not supported"),
    ("pcf", "N\tR\t\t\tN\t1", "S\tR\tTXF1\t\tN\t1", "only numerical telemetry"),
    ("pcf", "N\tR\t\t\tN\t1", "N\tR\tCAL1\t\tN\t1", "PCF_CURTX calibrations"),
    ("pcf", "5\t1\t\t\t\tN", "5\t1\t\tRW1_SPD\t\tN", "PCF_VALID conditions are not supported"),
    ("pcf", "N\tR\t\t\tN\t1", "N\tD\t\t\tN\t1", "only numerical telemetry"),
    ("pcf", "rpm\t4\t12", "rpm\t9\t18", "only numerical telemetry"),
    ("pcf", "rpm\t4\t12", "rpm\t14\t12", "PCF_PTC 14 is outside 1 to 13"),
    ("pcf", "rpm\t4\t12", "rpm\t\t12", "PCF_PTC is mandatory"),
    ("pcf", "rpm\t4\t12", "rpm\t4\t15", "PCF_PFC 15 is not a telemetry format of PCF_PTC 4"),
    ("pcf", "degC\t5\t1", "degC\t5\t4", "PCF_PFC 4 is not a telemetry format of PCF_PTC 5"),
    ("pcf", "degC", "deg_C", "PCF_UNIT 'deg_C' has 5 characters"),
    ("pcf", "Wheel 1 speed", "W" * 25, "has 25 characters and the limit is 24"),
    ("pcf", "1002", "1001", "pcf.dat line 2: duplicate PCF_PID 1001"),
    ("pcf", "1002", "4294967296", "PCF_PID 4294967296 is outside"),
    ("pcf", "RW1_SPD", "rw1_temp", "duplicate PCF_NAME RW1_TEMP"),
    ("pcf", "RW1_SPD", "GVAR1", "reserved prefix"),
    ("pcf", "RW1_SPD", "$SPD", "character outside"),
    ("pcf", "N\t0\t\tAOCS", "Q\t0\t\tAOCS", "PCF_USCON 'Q' must be one of Y, N"),
    ("ocp", "-10.0\t70.0", "-10.0\t1e999", "must both be numbers of type R"),
    ("ocp", "-10.0\t70.0", "-10.0\t70.000000000001", "has 15 characters and the limit is 14"),
    ("ocp", "-20.0\t80.0", "-20.0\t60.0", "hard limits must not be tighter"),
    ("ocp", "-20.0\t80.0", "-5.0\t80.0", "hard limits must not be tighter"),
    ("ocp", "1\tS\t-10.0", "1\tH\t-10.0", "found ['H', 'H']"),
    ("vdf", "RW1LAB", "", "VDF_NAME is mandatory"),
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
    extra = second.replace("RW1_TEMP", "RW2_TEMP").replace("1002", "1003")
    path.write_text(f"{first}\tmission note\n{second}\n{extra}\n")
    parameters = read_database(folder)
    assert [parameter.name for parameter in parameters] == ["RW1_SPD", "RW1_TEMP", "RW2_TEMP"]
    assert (parameters[2].consecutive_samples, parameters[2].checks) == (None, ())


def test_missing_table_is_an_input_error(folder):
    (folder / "ocp.dat").unlink()
    result = list_parameters(folder)
    assert result.returncode == 2
    assert "ocp.dat" in result.stderr


def test_hard_before_soft_is_rejected(folder):
    path = folder / "ocp.dat"
    path.write_text(path.read_text().replace("1\tS\t-10.0", "1\tH\t-10.0").replace("2\tH", "2\tS"))
    with pytest.raises(ValueError, match=r"found \['H', 'S'\]"):
        read_database(folder)


def test_hard_only_equal_and_exponent_limits_are_accepted(folder):
    replace(folder, "ocp", "S\t-4000\t4000", "H\t4000\t4000")
    replace(folder, "ocp", "-10.0\t70.0", "-1.0e+1\t69.99999999999")
    speed, temperature = read_database(folder)
    assert speed.checks == (LimitCheck("hard", 4000, 4000),)
    assert temperature.checks[0] == LimitCheck("soft", -10, 69.99999999999)
    assert "69.99999999999" in list_parameters(folder).stdout


def test_positions_are_sorted_as_numbers(folder):
    path = folder / "ocp.dat"
    path.write_text(path.read_text().replace("RW1_TEMP\t1", "RW1_TEMP\t9").replace("RW1_TEMP\t2", "RW1_TEMP\t10"))
    assert len(read_database(folder)[1].checks) == 2


def test_fields_added_by_later_issues_may_be_absent(folder):
    path = folder / "pcf.dat"
    path.write_text("".join("\t".join(line.split("\t")[:19]) + "\n" for line in path.read_text().splitlines()))
    (folder / "vdf.dat").write_text("RW1LAB\tSample\n")
    assert len(read_database(folder)) == 2


@pytest.mark.parametrize("table", ["pcf", "vdf"])
def test_table_without_records_is_rejected(folder, table):
    (folder / f"{table}.dat").write_text("")
    with pytest.raises(ValueError, match=f"{table}.dat: expected at least one record"):
        read_database(folder)


def test_text_outside_ascii_is_located(folder):
    path = folder / "pcf.dat"
    path.write_bytes(path.read_bytes().replace(b"Wheel 1 temperature", "Wheel 1 \u00b0C".encode()))
    with pytest.raises(ValueError, match="pcf.dat line 2: expected ASCII text"):
        read_database(folder)


def test_optional_field_with_only_spaces_has_no_value(folder):
    replace(folder, "pcf", "N\tR\t\t\tN\t1", "N\tR\t  \t\tN\t1")
    assert len(read_database(folder)) == 2
