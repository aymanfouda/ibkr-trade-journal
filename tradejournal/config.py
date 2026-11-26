"""Configuration: one TOML file, loaded into frozen dataclasses and checked at start-up.

Unknown keys are rejected so a typo cannot silently fall back to a default. The connection to
TWS is always read-only: the journal only reads executions.
"""

from __future__ import annotations

import dataclasses
import tomllib
import typing
from dataclasses import dataclass, field, fields
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .connection import ConnectionSettings
from .log_setup import LogSettings


class ConfigError(ValueError):
    """The configuration file is missing, unreadable or invalid."""


def _journal_connection() -> ConnectionSettings:
    return ConnectionSettings(client_id=103, readonly=True)


@dataclass(frozen=True)
class JournalSettings:
    database: str = "data/journal.sqlite"
    demo_database: str = "data/demo_journal.sqlite"
    report_folder: str = "reports"
    starting_equity: float = 0.0
    flex_time_zone: str = "America/New_York"
    stocks_only: bool = True


@dataclass(frozen=True)
class AppConfig:
    connection: ConnectionSettings = field(default_factory=_journal_connection)
    journal: JournalSettings = field(default_factory=JournalSettings)
    logging: LogSettings = field(default_factory=LogSettings)


def load_config(path: str) -> AppConfig:
    """Read, type-check and validate the TOML file at ``path``."""
    try:
        with open(path, "rb") as handle:
            raw = tomllib.load(handle)
    except FileNotFoundError:
        raise ConfigError("file not found (copy config.example.toml to config.toml and edit it)") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"not valid TOML: {exc}") from None

    sections = {f.name: f for f in fields(AppConfig)}
    unknown = sorted(set(raw) - set(sections))
    if unknown:
        raise ConfigError(f"unknown section(s): {', '.join(unknown)}")
    if "readonly" in raw.get("connection", {}):
        raise ConfigError("[connection] readonly cannot be set: the journal always connects read-only")

    hints = typing.get_type_hints(AppConfig)
    defaults = AppConfig()
    built = {name: _build(hints[name], raw.get(name, {}), name, getattr(defaults, name)) for name in sections}
    config = AppConfig(**built)
    _validate(config)
    return config


def _build(cls: type, raw: Any, section: str, default: Any) -> Any:
    if not isinstance(raw, dict):
        raise ConfigError(f"[{section}] must be a table")
    hints = typing.get_type_hints(cls)
    unknown = sorted(set(raw) - set(hints))
    if unknown:
        raise ConfigError(f"[{section}] unknown key(s): {', '.join(unknown)}")
    values = {name: _coerce(value, hints[name], f"{section}.{name}") for name, value in raw.items()}
    return dataclasses.replace(default, **values)


def _coerce(value: Any, hint: Any, where: str) -> Any:
    if hint is bool:
        if isinstance(value, bool):
            return value
    elif hint is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    elif hint is float:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    elif hint is str:
        if isinstance(value, str):
            return value
    elif typing.get_origin(hint) is tuple:
        item_type = typing.get_args(hint)[0]
        if isinstance(value, list):
            return tuple(_coerce(item, item_type, f"{where}[{i}]") for i, item in enumerate(value))
    else:
        raise ConfigError(f"{where}: unsupported setting type {hint}")
    expected = getattr(hint, "__name__", str(hint))
    raise ConfigError(f"{where}: expected {expected}, got {type(value).__name__} ({value!r})")


def _validate(config: AppConfig) -> None:
    problems: list[str] = []

    def need(condition: bool, message: str) -> None:
        if not condition:
            problems.append(message)

    c = config.connection
    need(0 < c.port < 65536, "connection.port must be 1..65535")
    need(c.client_id >= 0, "connection.client_id must be 0 or more")
    need(c.connect_timeout_sec > 0, "connection.connect_timeout_sec must be positive")
    need(len(c.reconnect_backoff_sec) > 0 and all(s > 0 for s in c.reconnect_backoff_sec),
         "connection.reconnect_backoff_sec needs at least one positive value")
    need(c.heartbeat_sec >= 5, "connection.heartbeat_sec must be 5 or more")

    j = config.journal
    need(j.starting_equity >= 0, "journal.starting_equity must be 0 (off) or positive")
    need(j.database != j.demo_database, "journal.database and journal.demo_database must differ")
    try:
        ZoneInfo(j.flex_time_zone)
    except (ZoneInfoNotFoundError, ValueError):
        problems.append(f"journal.flex_time_zone {j.flex_time_zone!r} is not a known time zone")

    lg = config.logging
    need(lg.level.upper() in ("DEBUG", "INFO", "WARNING", "ERROR"), "logging.level must be DEBUG, INFO, WARNING or ERROR")
    need(lg.max_file_mb > 0 and lg.backup_count >= 0, "logging.max_file_mb must be positive, backup_count 0 or more")
    need(lg.keep_days > 0 and lg.max_total_mb > 0, "logging.keep_days and logging.max_total_mb must be positive")

    if problems:
        raise ConfigError("invalid configuration:\n  - " + "\n  - ".join(problems))
