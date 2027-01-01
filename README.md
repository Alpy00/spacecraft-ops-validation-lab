# Spacecraft Operations Validation Lab

Can an operator still use the overtemperature procedure after a wheel-temperature parameter is renamed? This Python lab answers that release question for a fictional Earth observation spacecraft. It replays fixed telemetry, checks alarm behavior and resolves each procedure step against the selected mission database. All telemetry, thresholds, requirements and procedures are synthetic.

## Quick start

From the repository root, create an environment with Python 3.13 and install the dependencies.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the release demo.

```sh
python -m spacecraft_ops.demo
```

| Mission database | Procedures | Release decision | Evidence |
| --- | --- | --- | --- |
| v1 | v1 | Accept, 4/4 | All four requirements pass. |
| v2 | v1 | Reject, 3/4 | The wheel-temperature step still uses the retired mnemonic. |
| v2 | v2 | Accept, 4/4 | The corrected step resolves to the same physical channel. |

Read the [acceptance report](reports/acceptance.md) for measured evidence from all three runs. Use the [two-minute demo script](docs/demo.md) for a live walkthrough.

## Run an operator campaign

`python -m spacecraft_ops` runs all four scenarios with the v1 defaults. To evaluate an individual release, select its two packages. This example returns exit code 1.

```sh
python -m spacecraft_ops --database mission_db/v2.yaml --procedures procedures/v1.yaml
```

For an investigation, add `--scenario scenarios/procedure_references.yaml` or repeat `--scenario` for a chosen subset. Each replay scenario locates its recording relative to its own directory. The operator CLI returns `0` when every selected requirement passes, `1` for a requirement failure and `2` for an input or command-line error. The release demo verifies the expected verdicts and exit codes of all three operator runs, so the intentional rejection contributes to a successful demo.

Run the tests with `python -m pytest -q`. The **Spacecraft acceptance** workflow runs the release matrix and pytest on pushes and pull requests, compares the generated report with the example in the repository and displays the report in the job summary. [Workflow definition](.github/workflows/acceptance.yml)

## Procedure compatibility across releases

In both releases the recording channel is `RW1_TEMP`. Ground procedures address that channel by its mission database mnemonic. In v1 the mnemonic is also `RW1_TEMP`. In v2 it is `RW1_HOUSING_TEMP`. The database maps its mnemonic to the recording channel with the `source` field. This keeps every packet, threshold and expected event time identical across the experiment.

Requirement `REQ-RW-PROC-004` checks every step in the selected package, including procedures that no alarm invoked. It also requires the named wheel-temperature step to address the intended recording channel. With v2 and the old package, the alarm still opens at 7 s and its assigned procedure exists. The step inside that procedure fails reference validation. This static check has no telemetry event time. The corrected package changes one step parameter and its package version. [Scenario](scenarios/procedure_references.yaml) · [Original procedure](procedures/v1.yaml) · [Corrected procedure](procedures/v2.yaml)

## Compare two mission databases

The comparison shows what a new database changes and which operator procedures need attention, before any telemetry is replayed.

```sh
python -m spacecraft_ops.compare mission_db/v1.yaml mission_db/v2.yaml --procedures procedures/v1.yaml
```

```text
Parameter changes
  RW1_TEMP -> RW1_HOUSING_TEMP | renamed, still reads channel RW1_TEMP

Affected procedures
  BROKEN PROC-RW-OT-001 / Verify wheel temperature | use RW1_HOUSING_TEMP instead of RW1_TEMP

Parameters changed: 1 | Broken: 1 | To review: 0
```

Parameters are matched by recording channel, so a rename is not reported as a removal and an addition. Pass the procedure package written for the old database.

- `BROKEN` marks a step or alarm procedure that cannot work with the new database. Examples are a retired mnemonic, a removed alarm, an alarm without a valid limit and an alarm whose procedure is missing from the package.
- `REVIEW` marks one that still resolves while a limit, unit or other setting behind it changed. The campaign can still reject such a release, for example after a unit change.

The command returns `1` when anything is broken, `0` otherwise and `2` for an input error. It reads the YAML databases, not the SCOS-2000 tables. It complements the acceptance campaign, which still decides whether a release is accepted. The [comparison tests](tests/test_compare.py) cover renames, changed settings, invalid alarm rules, reused and removed mnemonics and alarm procedures.

## Physical realism of the recordings

The recordings are test signals for the alarm logic, not a thermal model. Their time scale is compressed.

For a lumped mass, the net heat flow is `Q = m c ΔT/Δt`. Assume a 5 kg wheel with the heat capacity of aluminium, 900 J/(kg K). The fastest step in the sustained recording, 9.9 °C in one second, would then need about 45 kW. A net 100 W would warm the same wheel by about 0.02 °C per second, so the rise from 60 to 76 °C would take about 12 minutes instead of 8 seconds.

On a real wheel, a jump like the transient spike would point to a sensor or telemetry fault. The 5 s persistence therefore filters short measurement glitches. Limits, persistence and freshness for a real mission would come from the wheel's thermal design and its housekeeping rate.

## Transient spike

| Mission time | RW1_TEMP | Evidence |
| --- | --- | --- |
| 1 s | 69.9 °C | A sample just below the limit leaves the timer clear. |
| 2 s | 70 °C | First sample at the high limit starts the timer. |
| 3 s | 74 °C | The peak sample arrives one second after the first high sample. |
| 4 s | 72 °C | The third high sample gives two seconds of observed persistence. |
| 5 s | 64 °C | The temperature falls below the limit and the timer resets. |

Opening an alarm requires a high sample at least five seconds after the first high sample. The earliest qualifying time would be 7 s. Recovery at 5 s ends this excursion. The expected verdict is `PASS REQ-RW-TEMP-001`.

The CLI prints every measurement and compares the unit, high samples, resets and opening times with the scenario. A missing spike fails the campaign even when the alarm count is zero.

Both recordings hold 69.9 °C at 1 s. A database that lowers the high limit to 69.9 °C or below turns that sample into a high sample and fails all three telemetry requirements. The replay does not detect a limit between 69.9 and 70 °C, but the [database comparison](#compare-two-mission-databases) lists it for review. Each replay scenario also states its `unit`, so a database that relabels the channel from `degC` to `K` is rejected.

## Sustained heating

Requirement `REQ-RW-TEMP-002` permits exactly one opening in the inclusive interval from 7 to 8 s. The acceptance window allows one sample period after the nominal opening time. Early, late, missing and duplicate openings fail this check. The telemetry-loss scenario replays the same recording and accepts the same interval.

```text
Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -
```

The first high sample arrives at 2 s. Five seconds later the evaluator emits an opening event. The three subsequent high measurements keep the alarm open. The opening row identifies the procedure selected by the mission database. The report prints the title and named step from the selected package.

```text
Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_TEMP] | Record the wheel temperature and mission time at alarm opening.
```

The scenario specifies the expected procedure ID independently. If timing passes but procedure lookup fails, the report identifies the `on_alarm_open.RW1_TEMP` database entry and the selected procedure catalog.

## Telemetry loss with an open alarm

Run `python -m spacecraft_ops --scenario scenarios/telemetry_loss.yaml` for requirement `REQ-RW-TEMP-003`. It reuses the sustained-heating recording. The alarm opens at 7 s and the final packet arrives at 10 s. The scenario then advances the mission clock beyond the end of the recording. Each row below is a clock reading of the last accepted measurement.

```text
Clock (s)  Last packet (s)  Last value (degC)  Age (s)  Freshness  Alarm
       12               10               74.5        2  FRESH      OPEN
       13               10               74.5        3  STALE      OPEN
       20               10               74.5       10  STALE      OPEN
```

Age is the clock time minus the last valid packet time. The v1 database allows an age of up to and including 2 s. At 13 s the reading is stale. The 74.5 °C value still refers to the packet at 10 s. Only an accepted below-limit measurement clears the open alarm.

The scenario's `clock_ticks_s` drives the replay, while `expected.clock_checks` specifies the required evidence at each instant. Raising only `parameters.RW1_TEMP.max_age_s` to 3 makes the 13 s check fail with `expected STALE, observed FRESH`.

## SCOS-2000 import tables

`python -m spacecraft_ops.scos2000` checks and lists a small synthetic database in the tab-separated format that the SCOS-2000 mission control system imports. The [sample folder](mission_db/scos2000/) holds the database version (`vdf.dat`), parameters (`pcf.dat`), monitoring settings (`ocf.dat`) and limits (`ocp.dat`).

```text
Name      Unit  Samples  Check       Low      High  Description
RW1_SPD   rpm         3  soft      -4000      4000  Wheel 1 speed
RW1_TEMP  degC        6  soft        -10        70  Wheel 1 temperature
RW1_TEMP  degC        6  hard        -20        80  Wheel 1 temperature
```

The [reader](spacecraft_ops/scos2000.py) checks column counts, field lengths, mandatory fields, value ranges, type and format codes, parameter names and references between the tables. It names the file of each problem, and the line when a record causes it, and returns exit code 2. Pass another folder as an argument to check it.

SCOS-2000 rules differ from the YAML databases in three ways that matter for this lab.

| Topic | YAML databases | SCOS-2000 tables |
| --- | --- | --- |
| Persistence | Elapsed seconds since the first high sample | Number of consecutive valid samples that violate the limit (`OCF_NBCHCK`) |
| Value equal to the limit | Starts the timer | Within limits |
| Parameter name | Any length | At most 8 characters, so `RW1_HOUSING_TEMP` from v2 does not fit |

`N` consecutive samples span only `N - 1` sampling intervals. At one sample per second, five seconds of persistence need six samples, so the sample sets `OCF_NBCHCK` to 6. A value of 5 would open the alarm after four seconds. The conversion holds only for this sampling rate and without gaps.

The column layout follows the SCOS-2000 Database Import ICD, EGOS-MCS-S2K-ICD-0001, issue 6.7 draft A of December 2009. The files have not been loaded into a real SCOS-2000 system. The sample contains only the tables this lab reads and is not a complete mission database.

The reader is narrower than the ICD. It accepts numerical telemetry (`PCF_PTC` 1 to 5) and rejects calibrations, validity conditions, synthetic parameters and checks other than soft and hard limits. It also rejects octal and hexadecimal integers, which the ICD allows, and hard limits tighter than the soft limits, which the ICD does not forbid. Files written for older ICD issues may omit the last four `pcf.dat` fields.

The four acceptance scenarios still run on the YAML databases only. The [reader tests](tests/test_scos2000.py) cover the sample and the rejection rules.

## Architecture and assumptions

```mermaid
flowchart LR
    SIM[Scripted simulator] --> CSV[Fixed telemetry CSV]
    CSV --> M[Replay and temperature monitor]
    S[Scenario YAML] -->|Clock ticks| M
    DB[Mission database] --> M
    DB --> V[Procedure reference check]
    P[Procedure package] --> V
    M -->|Events and clock readings| C[Requirement verdicts]
    V --> C
    S -->|Expected evidence| C
```

- A recording row contains `time_s,parameter,value`. Both fixtures contain one calibrated temperature channel sampled every second while packets are available. The mission database supplies its unit, which must match the unit in the replay scenario. Valid packets have the selected parameter, a finite value and a strictly increasing timestamp.
- The simulator emits deterministic one-hertz temperature profiles. Run `python -m spacecraft_ops.simulator sustained_heating` to see the CSV. The simulator and replay reader produce identical `Sample` objects. The temperature monitor accepts packets through `receive` and advances packet-free time through `advance_to`. All times are integer mission seconds. At a shared timestamp the replay processes the packet before the clock check.
- YAML files are read strictly. Duplicate keys, missing fields and numbers that YAML would reinterpret, such as `1:10` or `010`, are input errors with exit code 2. A database that no longer contains the monitored channel is a requirement failure with exit code 1.
- Equality with the high limit starts the timer at zero. A subsequent high sample qualifies when elapsed time reaches the configured duration. A below-limit sample clears the timer and the alarm. Each scenario starts from a clear state.
- Before the first valid packet, a clock check reports `NO_DATA` and displays a dash for the last value, timestamp and age. After a gap longer than `max_age_s`, the next high sample starts a new measured interval at zero. An already open alarm survives the gap. A database without `max_age_s` has no gap check and fails the telemetry-loss requirement.

## Requirement coverage

| Requirement | Acceptance evidence | Pytest test |
| --- | --- | --- |
| REQ-RW-TEMP-001 | High samples at 2, 3 and 4 s, reset at 5 s, zero alarm openings | `test_transient_spike_is_recorded_without_opening_alarm` |
| REQ-RW-TEMP-001, sensitivity check | Changing only persistence to 2 s opens an alarm at 4 s. The same scenario rejects the candidate with exit code 1. | `test_shorter_candidate_persistence_rejects_same_recording` |
| REQ-RW-TEMP-001, timer reset | A second excursion starts at zero after a below-limit sample. | `test_below_limit_sample_restarts_persistence_for_next_excursion` |
| REQ-RW-TEMP-002 | One opening at 7 s, alarm still open through 10 s, assigned procedure and named step in the report | `test_campaign_reports_one_opening_and_its_procedure` |
| REQ-RW-TEMP-002, timing bounds | Accept an opening at 8 s. Reject openings at 6 or 9 s. | `test_opening_window_bounds` |
| REQ-RW-TEMP-002, duplicate events | Reject two opening events even when both fall inside the allowed window. | `test_two_openings_inside_window_fail_timing_check` |
| REQ-RW-TEMP-002, missing procedure | Timing passes, the package fails and the campaign still evaluates the next requirement. | `test_campaign_rejects_missing_procedure_and_finishes_remaining_scenario` |
| REQ-RW-TEMP-002 and 003, shared timing | A candidate that opens at 8 s passes the whole campaign. | `test_latest_accepted_opening_passes_the_whole_campaign` |
| REQ-RW-TEMP-003 | The last value stays at 74.5 °C, ages progress through 2, 3 and 10 s, freshness expires and the alarm stays open. | `test_campaign_reports_last_measurement_and_open_alarm_through_dropout` |
| REQ-RW-TEMP-003, sensitivity check | A 3 s maximum age fails the freshness check at 13 s. | `test_longer_freshness_limit_rejects_candidate` |
| REQ-RW-TEMP-003, retained alarm | An incorrect CLEAR state at 13 s fails acceptance even when the last measurement, age and freshness match. | `test_clock_check_rejects_loss_of_open_alarm` |
| REQ-RW-TEMP-003, last measurement | A wrong last value, packet time or age fails acceptance, as does a scheduled check whose tick never ran. | `test_clock_check_rejects_wrong_last_measurement` |
| REQ-RW-TEMP-003, no contact and recovery | A header-only recording supports clock checks. After a dropout, the first valid packet refreshes the data and a below-limit packet clears the alarm. | `test_clock_advances_in_recording_with_no_packets`, `test_packet_order_and_recovery_on_the_test_clock` |
| REQ-RW-TEMP-003, validity and persistence | A rejected packet leaves the last valid measurement intact. A pending alarm needs new evidence after a stale gap. | `test_rejected_measurement_cannot_refresh_telemetry_or_clear_alarm`, `test_pending_timer_restarts_after_a_stale_gap` |
| REQ-RW-TEMP-001 to 003, database drift | A changed unit or a high limit of 69.9 °C or lower fails all three requirements. | `test_unit_or_lowered_limit_rejects_release` |
| REQ-RW-TEMP-001 to 003, scenario completeness | A replay scenario without an expected unit is an input error with exit code 2. | `test_replay_scenario_must_state_expected_unit` |
| All requirements, malformed input | Ambiguous, incomplete or malformed files end with exit code 2. | `test_malformed_file_is_an_input_error`, `test_malformed_recording_is_rejected` |
| REQ-RW-PROC-004 | Accept v1/v1, reject v2/v1 with the procedure and step name, accept v2/v2. | `test_release_matrix` |
| REQ-RW-PROC-004, reference integrity | Detect a missing required step, a broken reference in an unassigned procedure and an existing mnemonic for the wrong channel. | `test_reference_check_covers_unassigned_procedures_and_missing_steps`, `test_reference_to_existing_but_wrong_channel_fails` |

The [scenario files](scenarios/) contain the operator's expectations. The [v1 procedure package](procedures/v1.yaml) defines the response to an alarm. The [tests](tests/) exercise each decision through the CLI and check rule behavior directly.
