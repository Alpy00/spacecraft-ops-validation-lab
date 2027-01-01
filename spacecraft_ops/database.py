"""Load mission databases, procedure packages and scenarios, and reject ambiguous or incomplete files."""

from pathlib import Path

import yaml

from .alarms import TemperatureMonitor, TemperatureRule
from .procedures import parameter_index, step_parameters
from .telemetry import INTEGER, REAL


class StrictLoader(yaml.SafeLoader):
    """Plain YAML keeps the last of two equal keys and reads 1:10 as 70. Both are errors here."""

    def compose_mapping_node(self, anchor):
        node = super().compose_mapping_node(anchor)
        seen = set()
        for key, _ in node.value:
            if isinstance(key, yaml.ScalarNode):
                if (key.tag, key.value) in seen:
                    raise yaml.composer.ComposerError(None, None, f"duplicate key {key.value!r}", key.start_mark)
                seen.add((key.tag, key.value))
        return node

    def construct_decimal(self, node):
        text = self.construct_scalar(node)
        pattern, convert = (INTEGER, int) if node.tag.endswith(":int") else (REAL, float)
        if not pattern.fullmatch(text):
            raise yaml.constructor.ConstructorError(
                None, None, f"{text!r} must be a plain decimal number", node.start_mark
            )
        return convert(text)


for tag in ("tag:yaml.org,2002:int", "tag:yaml.org,2002:float"):
    StrictLoader.add_constructor(tag, StrictLoader.construct_decimal)


def load_mapping(path: Path, *required: str) -> dict:
    try:
        document = yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader)
    except RecursionError as exc:
        raise ValueError(f"{path}: nested too deeply") from exc
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError(f"{path}: expected a YAML mapping")
    missing = [field for field in required if field not in document]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    return document


def load_database(path: Path) -> dict:
    database = load_mapping(path, "version", "parameters")
    bindings = database.setdefault("on_alarm_open", {})
    try:
        parameter_index(database["parameters"])
        if not isinstance(bindings, dict) or not all(
            isinstance(text, str) and text.strip() for pair in bindings.items() for text in pair
        ):
            raise ValueError("on_alarm_open must map parameter names to procedure names")
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    return database


def load_package(path: Path) -> dict:
    package = load_mapping(path, "version", "procedures")
    try:
        step_parameters(package["procedures"])
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    return package


def alarm_rule(channel: str, name: str, definition: dict) -> tuple[TemperatureRule, int | None]:
    """Build the alarm rule of one parameter, or explain why its definition cannot drive an alarm."""
    settings = {key: value for key, value in definition.items() if key not in ("source", "max_age_s")}
    fields = {"unit", "high_limit", "persistence_s"}
    for label, names in (("missing", fields - settings.keys()), ("unknown", settings.keys() - fields)):
        if names:
            raise ValueError(f"parameters.{name}: {label} {', '.join(sorted(map(str, names)))}")
    max_age_s = definition.get("max_age_s")
    try:
        rule = TemperatureRule(channel, **settings)
        TemperatureMonitor(rule, max_age_s)
    except ValueError as exc:
        raise ValueError(f"parameters.{name}: {exc}") from exc
    return rule, max_age_s
