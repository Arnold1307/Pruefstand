"""Layered TOML settings, modelled on PR-Agent's configuration.toml.

Defaults ship with the package. A repository-level ``.pruefstand.toml`` (or an
explicit ``--config`` path) and CLI overrides ``--section.key=value`` may change
existing keys only. Secrets, endpoints and the model opt-in never live here;
they stay in protected environment variables.
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path
from string import Template
from typing import Any

SETTINGS_DIR = Path(__file__).resolve().parent / "settings"
MAX_CONFIG_BYTES = 100_000
OUTPUT_FORMATS = {"markdown", "json"}


class ConfigError(ValueError):
    """Configuration file or override is invalid."""


def load_toml(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"configuration file is unavailable: {path.name}") from exc
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError(f"configuration file exceeds {MAX_CONFIG_BYTES} bytes")
    try:
        return tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"configuration file is not valid TOML: {path.name}") from exc


def _coerce(value: Any, default: Any, key: str) -> Any:
    """Coerce an override to the type of the shipped default."""
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in {"true", "false", "1", "0", "yes", "no"}:
            return value.lower() in {"true", "1", "yes"}
    elif isinstance(default, int):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value)
    elif isinstance(default, str):
        if isinstance(value, str):
            return value
    elif isinstance(default, list):
        if isinstance(value, list) and all(isinstance(x, str) for x in value):
            return value
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
    raise ConfigError(f"{key} has an invalid type")


class Settings:
    """Read-only view over merged settings: ``settings.get("pr_reviewer", "num_max_findings")``."""

    def __init__(self, data: dict[str, dict[str, Any]], prompts: dict[str, dict[str, str]]) -> None:
        self._data = data
        self.prompts = prompts

    def get(self, section: str, key: str) -> Any:
        try:
            return self._data[section][key]
        except KeyError as exc:
            raise ConfigError(f"unknown setting {section}.{key}") from exc

    def section(self, name: str) -> dict[str, Any]:
        if name not in self._data:
            raise ConfigError(f"unknown settings section {name}")
        return dict(self._data[name])

    def as_dict(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self._data)

    def render(self, section: str, key: str, **values: Any) -> str:
        try:
            template = self.prompts[section][key]
        except KeyError as exc:
            raise ConfigError(f"unknown prompt {section}.{key}") from exc
        return Template(template).safe_substitute({k: str(v) for k, v in values.items()}).strip()


def _apply(data: dict[str, dict[str, Any]], section: str, key: str, value: Any) -> None:
    if section not in data:
        raise ConfigError(f"unknown settings section {section}")
    if key not in data[section]:
        raise ConfigError(f"unknown setting {section}.{key}")
    data[section][key] = _coerce(value, data[section][key], f"{section}.{key}")


def parse_overrides(args: list[str]) -> list[tuple[str, str, str]]:
    """Parse ``--section.key=value`` arguments; anything else is rejected."""
    overrides = []
    for arg in args:
        if not arg.startswith("--") or "=" not in arg or "." not in arg.split("=", 1)[0]:
            raise ConfigError(f"unsupported argument: {arg.split('=', 1)[0]}")
        name, value = arg[2:].split("=", 1)
        section, key = name.split(".", 1)
        overrides.append((section, key, value))
    return overrides


def load_settings(config_path: Path | None = None,
                  overrides: list[tuple[str, str, str]] | None = None) -> Settings:
    data = load_toml(SETTINGS_DIR / "configuration.toml")
    prompts = load_toml(SETTINGS_DIR / "prompts.toml")
    if config_path is not None:
        for section, values in load_toml(config_path).items():
            if not isinstance(values, dict):
                raise ConfigError(f"settings section {section} must be a table")
            for key, value in values.items():
                _apply(data, section, key, value)
    for section, key, value in overrides or []:
        _apply(data, section, key, value)
    if data["config"]["publish_output"]:
        raise ConfigError("config.publish_output=true is not permitted: Prüfstand never writes to GitLab or GitHub")
    if data["config"]["output_format"] not in OUTPUT_FORMATS:
        raise ConfigError("config.output_format must be markdown or json")
    if not 1_000 <= data["config"]["max_model_chars"] <= 200_000:
        raise ConfigError("config.max_model_chars must be between 1000 and 200000")
    labels = data["pr_description"]["custom_labels"]
    if not 1 <= len(labels) <= 20 or any(not 0 < len(label) <= 40 or "\n" in label for label in labels):
        raise ConfigError("pr_description.custom_labels needs 1–20 single-line labels of at most 40 characters")
    for section, key, upper in (("pr_reviewer", "num_max_findings", 50),
                                ("pr_code_suggestions", "num_code_suggestions", 20),
                                ("pr_code_suggestions", "suggestions_score_threshold", 10)):
        if not 0 <= data[section][key] <= upper:
            raise ConfigError(f"{section}.{key} must be between 0 and {upper}")
    return Settings(data, prompts)


def default_config_path(cwd: Path | None = None) -> Path | None:
    """Return ``.pruefstand.toml`` in the working directory, if present."""
    candidate = (cwd or Path.cwd()) / ".pruefstand.toml"
    return candidate if candidate.is_file() else None
