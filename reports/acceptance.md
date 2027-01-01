# Spacecraft operations acceptance report

The same four requirements and two fixed synthetic recordings were used in all three runs. Each decision and exit code below comes from a separate invocation of the operator CLI.

| Database | Procedures | Transient | Sustained | Dropout | Step references | CLI exit | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v1 | v1 | PASS | PASS | PASS | PASS | 0 | ACCEPT |
| v2 | v1 | PASS | PASS | PASS | FAIL | 1 | REJECT |
| v2 | v2 | PASS | PASS | PASS | PASS | 0 | ACCEPT |

## Release finding

```text
FAIL PROC-RW-OT-001 / Verify wheel temperature | parameter RW1_TEMP is absent from mission_db/v2.yaml
  In procedures/v1.yaml, set this step's parameter to RW1_HOUSING_TEMP (channel RW1_TEMP).
```

## Execution evidence

Expand a run to see the measurements, event times, procedure steps and requirement verdicts.

<details><summary>Database v1 with procedures v1 (ACCEPT)</summary>

```sh
python -m spacecraft_ops --database mission_db/v1.yaml --procedures procedures/v1.yaml
```

```text
REQ-RW-TEMP-001 | Record a transient high temperature and reset the persistence timer without opening an overtemperature alarm.
Mission database v1 | Procedure package v1 | Recording transient_spike.csv
Recording channel RW1_TEMP -> mission parameter RW1_TEMP
Rule: RW1_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            58                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            74                 1  CLEAR   -
       4            72                 2  CLEAR   -
       5            64                 -  CLEAR   Below limit, timer reset
       6            62                 -  CLEAR   -

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4], observed [2, 3, 4]
PASS timer_reset_times_s: expected [5], observed [5]
PASS alarm_open_times_s: expected [], observed []
PASS REQ-RW-TEMP-001

REQ-RW-TEMP-002 | Open one overtemperature alarm during sustained heating and identify the operator procedure.
Mission database v1 | Procedure package v1 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_TEMP
Rule: RW1_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_TEMP] | Record the wheel temperature and mission time at alarm opening.

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS procedure_on_open: expected ['PROC-RW-OT-001'], observed ['PROC-RW-OT-001']
PASS REQ-RW-TEMP-002

REQ-RW-TEMP-003 | Retain an open overtemperature alarm and report the age of its last valid measurement during telemetry loss.
Mission database v1 | Procedure package v1 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_TEMP
Rule: RW1_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_TEMP] | Record the wheel temperature and mission time at alarm opening.

Clock checks | FRESH through age 2 s
Clock (s)  Last packet (s)  Last value (degC)  Age (s)  Freshness  Alarm
       12               10               74.5        2  FRESH      OPEN
       13               10               74.5        3  STALE      OPEN
       20               10               74.5       10  STALE      OPEN

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS clock_ticks_s: expected [12, 13, 20], observed [12, 13, 20]
PASS clock evidence: last measurement, age, freshness and alarm match at every tick
PASS REQ-RW-TEMP-003

REQ-RW-PROC-004 | Resolve every procedure step parameter in the selected database and verify the wheel-temperature step reads the intended channel.
Mission database v1 | Procedure package v1 | Static package check
PASS PROC-RW-OT-001 / Verify wheel temperature | RW1_TEMP resolves in mission_db/v1.yaml
PASS REQ-RW-PROC-004

Campaign: 4/4 scenarios passed
```

</details>

<details><summary>Database v2 with procedures v1 (REJECT)</summary>

```sh
python -m spacecraft_ops --database mission_db/v2.yaml --procedures procedures/v1.yaml
```

```text
REQ-RW-TEMP-001 | Record a transient high temperature and reset the persistence timer without opening an overtemperature alarm.
Mission database v2 | Procedure package v1 | Recording transient_spike.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            58                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            74                 1  CLEAR   -
       4            72                 2  CLEAR   -
       5            64                 -  CLEAR   Below limit, timer reset
       6            62                 -  CLEAR   -

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4], observed [2, 3, 4]
PASS timer_reset_times_s: expected [5], observed [5]
PASS alarm_open_times_s: expected [], observed []
PASS REQ-RW-TEMP-001

REQ-RW-TEMP-002 | Open one overtemperature alarm during sustained heating and identify the operator procedure.
Mission database v2 | Procedure package v1 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_TEMP] | Record the wheel temperature and mission time at alarm opening.

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS procedure_on_open: expected ['PROC-RW-OT-001'], observed ['PROC-RW-OT-001']
PASS REQ-RW-TEMP-002

REQ-RW-TEMP-003 | Retain an open overtemperature alarm and report the age of its last valid measurement during telemetry loss.
Mission database v2 | Procedure package v1 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_TEMP] | Record the wheel temperature and mission time at alarm opening.

Clock checks | FRESH through age 2 s
Clock (s)  Last packet (s)  Last value (degC)  Age (s)  Freshness  Alarm
       12               10               74.5        2  FRESH      OPEN
       13               10               74.5        3  STALE      OPEN
       20               10               74.5       10  STALE      OPEN

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS clock_ticks_s: expected [12, 13, 20], observed [12, 13, 20]
PASS clock evidence: last measurement, age, freshness and alarm match at every tick
PASS REQ-RW-TEMP-003

REQ-RW-PROC-004 | Resolve every procedure step parameter in the selected database and verify the wheel-temperature step reads the intended channel.
Mission database v2 | Procedure package v1 | Static package check
FAIL PROC-RW-OT-001 / Verify wheel temperature | parameter RW1_TEMP is absent from mission_db/v2.yaml
  In procedures/v1.yaml, set this step's parameter to RW1_HOUSING_TEMP (channel RW1_TEMP).
FAIL REQ-RW-PROC-004

Campaign: 3/4 scenarios passed
```

</details>

<details><summary>Database v2 with procedures v2 (ACCEPT)</summary>

```sh
python -m spacecraft_ops --database mission_db/v2.yaml --procedures procedures/v2.yaml
```

```text
REQ-RW-TEMP-001 | Record a transient high temperature and reset the persistence timer without opening an overtemperature alarm.
Mission database v2 | Procedure package v2 | Recording transient_spike.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            58                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            74                 1  CLEAR   -
       4            72                 2  CLEAR   -
       5            64                 -  CLEAR   Below limit, timer reset
       6            62                 -  CLEAR   -

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4], observed [2, 3, 4]
PASS timer_reset_times_s: expected [5], observed [5]
PASS alarm_open_times_s: expected [], observed []
PASS REQ-RW-TEMP-001

REQ-RW-TEMP-002 | Open one overtemperature alarm during sustained heating and identify the operator procedure.
Mission database v2 | Procedure package v2 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_HOUSING_TEMP] | Record the wheel temperature and mission time at alarm opening.

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS procedure_on_open: expected ['PROC-RW-OT-001'], observed ['PROC-RW-OT-001']
PASS REQ-RW-TEMP-002

REQ-RW-TEMP-003 | Retain an open overtemperature alarm and report the age of its last valid measurement during telemetry loss.
Mission database v2 | Procedure package v2 | Recording sustained_heating.csv
Recording channel RW1_TEMP -> mission parameter RW1_HOUSING_TEMP
Rule: RW1_HOUSING_TEMP >= 70 degC for 5 s

Time (s)  Value (degC)  High elapsed (s)  Alarm   Event
       0            60                 -  CLEAR   -
       1          69.9                 -  CLEAR   -
       2            70                 0  CLEAR   Reached high limit, timer started
       3            71                 1  CLEAR   -
       4          72.5                 2  CLEAR   -
       5            73                 3  CLEAR   -
       6            74                 4  CLEAR   -
       7          75.5                 5  OPEN    Alarm opened -> PROC-RW-OT-001
       8            76                 6  OPEN    -
       9            75                 7  OPEN    -
      10          74.5                 8  OPEN    -

Operator procedure PROC-RW-OT-001 | Assess reaction-wheel overtemperature
  Verify wheel temperature [RW1_HOUSING_TEMP] | Record the wheel temperature and mission time at alarm opening.

Clock checks | FRESH through age 2 s
Clock (s)  Last packet (s)  Last value (degC)  Age (s)  Freshness  Alarm
       12               10               74.5        2  FRESH      OPEN
       13               10               74.5        3  STALE      OPEN
       20               10               74.5       10  STALE      OPEN

PASS unit: expected degC, observed degC
PASS high_sample_times_s: expected [2, 3, 4, 5, 6, 7, 8, 9, 10], observed [2, 3, 4, 5, 6, 7, 8, 9, 10]
PASS timer_reset_times_s: expected [], observed []
PASS alarm_open_window_s: expected one opening in [7, 8], observed [7]
PASS clock_ticks_s: expected [12, 13, 20], observed [12, 13, 20]
PASS clock evidence: last measurement, age, freshness and alarm match at every tick
PASS REQ-RW-TEMP-003

REQ-RW-PROC-004 | Resolve every procedure step parameter in the selected database and verify the wheel-temperature step reads the intended channel.
Mission database v2 | Procedure package v2 | Static package check
PASS PROC-RW-OT-001 / Verify wheel temperature | RW1_HOUSING_TEMP resolves in mission_db/v2.yaml
PASS REQ-RW-PROC-004

Campaign: 4/4 scenarios passed
```

</details>
