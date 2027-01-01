"""Resolve recording channels and validate operator-facing parameter names."""

from pathlib import Path


def parameter_index(parameters: dict) -> dict[str, str]:
    """Map each stable recording channel to its unique mission database mnemonic."""
    if not isinstance(parameters, dict):
        raise ValueError("Database parameters must be a mapping")
    by_source = {}
    for name, definition in parameters.items():
        if not isinstance(name, str) or not name or not isinstance(definition, dict):
            raise ValueError(f"Invalid parameter definition for {name!r}")
        source = definition.get("source", name)
        if not isinstance(source, str) or not source:
            raise ValueError(f"parameters.{name}.source must be a channel name")
        if source in by_source:
            raise ValueError(f"Ambiguous recording channel {source}: {by_source[source]} and {name}")
        by_source[source] = name
    return by_source


def step_parameters(catalog: dict) -> dict[tuple[str, str], str]:
    if not isinstance(catalog, dict):
        raise ValueError("Procedure catalog must be a mapping")
    references = {}
    for procedure_id, procedure in catalog.items():
        if not isinstance(procedure_id, str) or not isinstance(procedure, dict):
            raise ValueError(f"Invalid procedure definition for {procedure_id!r}")
        if not isinstance(procedure.get("title"), str) or not isinstance(procedure.get("steps"), list):
            raise ValueError(f"{procedure_id} needs a title and a list of steps")
        for step in procedure["steps"]:
            if not isinstance(step, dict):
                raise ValueError(f"Invalid step in {procedure_id}")
            name, parameter, instruction = (step.get(key) for key in ("name", "parameter", "instruction"))
            if not all(isinstance(value, str) and value.strip() for value in (name, parameter, instruction)):
                raise ValueError(f"Each step in {procedure_id} needs a name, parameter and instruction")
            key = (procedure_id, name)
            if key in references:
                raise ValueError(f"Duplicate step name in {procedure_id}: {name}")
            references[key] = parameter
    return references


def check_procedure_references(
    parameters: dict, catalog: dict, expected: dict, database_path: Path, procedures_path: Path
) -> bool:
    if not isinstance(expected, dict) or expected.get("unresolved_references") != []:
        raise ValueError("Procedure reference acceptance requires expected.unresolved_references: []")
    assignments = expected.get("required_step_channels")
    if not isinstance(assignments, dict) or not assignments:
        raise ValueError("required_step_channels must specify the required procedure steps")
    by_source = parameter_index(parameters)
    required = {}
    for procedure_id, steps in assignments.items():
        if not isinstance(steps, dict) or not steps:
            raise ValueError(f"Expected step-to-channel mapping for {procedure_id}")
        for name, source in steps.items():
            if not all(isinstance(item, str) and item for item in (procedure_id, name, source)):
                raise ValueError("Required procedure, step and channel names must be nonempty strings")
            required[procedure_id, name] = source

    actual = step_parameters(catalog)
    failures = 0
    for procedure_id, name in sorted(actual.keys() | required.keys()):
        key = (procedure_id, name)
        selected = actual.get(key)
        source = required.get(key)
        target = by_source.get(source)
        if selected is None:
            issue = "required step is missing"
        elif selected not in parameters:
            issue = f"parameter {selected} is absent from {database_path}"
        elif source is not None and selected != target:
            issue = f"parameter {selected} does not read required recording channel {source}"
        else:
            print(f"PASS {procedure_id} / {name} | {selected} resolves in {database_path}")
            continue
        failures += 1
        print(f"FAIL {procedure_id} / {name} | {issue}")
        if target is not None:
            print(f"  In {procedures_path}, set this step's parameter to {target} (channel {source}).")
        elif source is not None:
            print(f"  Review {database_path} for required channel {source}.")
        else:
            print(f"  Review this step's parameter in {procedures_path}.")
    return failures == 0
