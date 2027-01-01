# Two-minute demo

Start in the repository root with the Python environment active. Have the two procedure YAML files and the sample report open beside the terminal.

### 0:00–0:20 — The release question

Show the three decisions with `python -m spacecraft_ops.demo`.

“A release engineer has a candidate mission database for a fictional Earth observation spacecraft. Before accepting it, I want to know whether our wheel alarm and its operator procedure still work together. I can replay the same inputs against each release. The baseline passes all four requirements.”

### 0:20–0:45 — Hold the telemetry fixed

In the [report](../reports/acceptance.md), expand the mixed-version run. Show the sustained-heating row at 7 s and the clock check at 13 s.

“The recording is a compressed test signal. A real wheel housing warms over minutes. The signal reaches the limit at two seconds. Five seconds later the alarm opens at 75.5 degrees Celsius. It opens once. In the dropout test the last packet is three seconds old at this checkpoint. The data is stale and the alarm is still open. All three telemetry checks pass on the candidate.”

### 0:45–1:25 — Find the broken operator step

```sh
python -m spacecraft_ops --database mission_db/v2.yaml --procedures procedures/v1.yaml --scenario scenarios/procedure_references.yaml
echo $?
```

“The candidate renamed the mission parameter to RW1_HOUSING_TEMP. Watch what happens with the old procedures. The check names the procedure, PROC-RW-OT-001, and the step, Verify wheel temperature. That step still requests RW1_TEMP. Its recording channel exists, but its old mission mnemonic is absent. The CLI returns one. Alarm timing alone would have missed this release defect.”

### 1:25–2:00 — Fix and rerun

Show the `parameter` field in [the corrected procedure](../procedures/v2.yaml). Run the full campaign.

```sh
python -m spacecraft_ops --database mission_db/v2.yaml --procedures procedures/v2.yaml
```

“I changed the step to the mnemonic assigned to the same physical channel. Now all four requirements pass on the same recordings. The report keeps the measurements, the rejected combination and the corrected result together. The repository tests also assert that the broken combination returns one, so a validator that accepts everything would fail CI.”
