"""Strict, version-pinned TraceCanary contract handling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tracecanary.canonical import InputError, load_json

SUPPORTED_CONTRACT_VERSION = "tracecanary/v1"
SUPPORTED_SEMCONV_VERSION = "opentelemetry/semconv/1.43.0"
DEFAULT_MAX_INPUT_BYTES = 5_000_000
DEFAULT_MAX_NESTING = 100
DEFAULT_MAX_BATCH_FILES = 256
# Contract files and drafts are read with these limits on every surface:
# the loader, CLI and desktop review, and the desktop draft editor.
CONTRACT_MAX_BYTES = 1_000_000
CONTRACT_MAX_DEPTH = 50
COMPARISON_MODES = ("aggregate", "span_identity")


class ContractError(ValueError):
    """An invalid or unsupported contract."""


@dataclass(frozen=True)
class Canary:
    label: str
    category: str
    value: str


@dataclass(frozen=True)
class RetainedField:
    scope: str
    key: str
    preserve_value: bool = False


@dataclass(frozen=True)
class Contract:
    contract_version: str
    semantic_conventions_version: str
    canaries: tuple[Canary, ...]
    forbidden_attribute_keys: tuple[str, ...]
    forbidden_attribute_key_prefixes: tuple[str, ...]
    forbidden_path_prefixes: tuple[str, ...]
    required_retained_fields: tuple[RetainedField, ...]
    max_input_bytes: int
    max_nesting: int
    max_batch_files: int
    comparison_mode: str = "aggregate"


def load_contract(path: Path) -> Contract:
    try:
        raw = load_json(path, max_bytes=CONTRACT_MAX_BYTES, max_depth=CONTRACT_MAX_DEPTH)
    except InputError as exc:
        raise ContractError(str(exc)) from exc
    return parse_contract(raw)


def parse_contract(raw: Any) -> Contract:
    if not isinstance(raw, dict):
        raise ContractError("contract must be a JSON object")
    allowed = {
        "contract_version",
        "semantic_conventions_version",
        "canaries",
        "forbidden_attribute_keys",
        "forbidden_attribute_key_prefixes",
        "forbidden_path_prefixes",
        "required_retained_fields",
        "comparison_mode",
        "limits",
    }
    unknown = set(raw) - allowed
    if unknown:
        raise ContractError("contract contains unsupported fields")
    required = {"contract_version", "semantic_conventions_version", "canaries", "required_retained_fields"}
    if set(raw) & required != required:
        raise ContractError("contract is missing required fields")
    version = raw["contract_version"]
    semconv = raw["semantic_conventions_version"]
    if version != SUPPORTED_CONTRACT_VERSION:
        raise ContractError("unsupported contract version")
    if semconv != SUPPORTED_SEMCONV_VERSION:
        raise ContractError("unsupported semantic-conventions version")
    canaries = _parse_canaries(raw["canaries"])
    retained = _parse_retained(raw["required_retained_fields"])
    keys = _string_list(raw.get("forbidden_attribute_keys", []), "forbidden_attribute_keys")
    key_prefixes = _string_list(raw.get("forbidden_attribute_key_prefixes", []), "forbidden_attribute_key_prefixes")
    paths = _string_list(raw.get("forbidden_path_prefixes", []), "forbidden_path_prefixes")
    comparison_mode = raw.get("comparison_mode", "aggregate")
    require_comparison_mode(comparison_mode, retained)
    if any(not item.startswith("/") for item in paths):
        raise ContractError("forbidden path prefixes must be JSON pointers")
    _reject_reportable_canary_values(canaries, retained, keys, key_prefixes, paths)
    max_bytes, max_nesting, max_batch_files = _parse_limits(raw.get("limits", {}))
    return Contract(
        contract_version=version,
        semantic_conventions_version=semconv,
        canaries=canaries,
        forbidden_attribute_keys=keys,
        forbidden_attribute_key_prefixes=key_prefixes,
        forbidden_path_prefixes=paths,
        required_retained_fields=retained,
        max_input_bytes=max_bytes,
        max_nesting=max_nesting,
        max_batch_files=max_batch_files,
        comparison_mode=comparison_mode,
    )


def _reject_line_breaks(value: str, message: str) -> None:
    """Reject newlines in text that is copied into every report.

    A canary value of a single newline is a substring of every rendering,
    so the protected-value check fails closed on a clean trace. Other
    controls, such as a unit separator inside a longer sentinel, stay
    legal: batch output must still fail closed without echoing them.
    """
    if "\n" in value or "\r" in value:
        raise ContractError(message)


def _parse_canaries(value: Any) -> tuple[Canary, ...]:
    if not isinstance(value, list) or not value:
        raise ContractError("canaries must be a non-empty list")
    result: list[Canary] = []
    labels: set[str] = set()
    values: set[str] = set()
    for item in value:
        if not isinstance(item, dict) or set(item) != {"label", "category", "value"}:
            raise ContractError("each canary must contain label, category and value")
        label, category, canary_value = item["label"], item["category"], item["value"]
        if not all(isinstance(part, str) and part for part in (label, category, canary_value)):
            raise ContractError("canary label, category and value must be non-empty strings")
        for part in (label, category, canary_value):
            _reject_line_breaks(part, "canary label, category and value must not contain a newline")
        if label in labels or canary_value in values:
            raise ContractError("canary labels and values must be unique")
        labels.add(label)
        values.add(canary_value)
        result.append(Canary(label, category, canary_value))
    for canary in result:
        if any(value in canary.label or value in canary.category for value in values):
            raise ContractError("canary labels and categories must not contain canary values")
    return tuple(result)


def require_comparison_mode(mode: Any, retained: tuple[RetainedField, ...]) -> None:
    """Refuse a mode that would silently compare less than the contract asks for."""
    if not isinstance(mode, str) or mode not in COMPARISON_MODES:
        raise ContractError("comparison_mode must be aggregate or span_identity")
    if mode != "span_identity" and any(field.preserve_value for field in retained):
        raise ContractError("preserve_value requires comparison_mode span_identity")


def _parse_retained(value: Any) -> tuple[RetainedField, ...]:
    if not isinstance(value, list):
        raise ContractError("required_retained_fields must be a list")
    result: list[RetainedField] = []
    seen: set[tuple[str, str]] = set()
    for item in value:
        if not isinstance(item, dict) or not {"scope", "key"} <= set(item) <= {"scope", "key", "preserve_value"}:
            raise ContractError("each required retained field must contain scope and key, and may contain preserve_value")
        scope, key, preserve_value = item["scope"], item["key"], item.get("preserve_value", False)
        if not isinstance(preserve_value, bool):
            raise ContractError("preserve_value must be true or false")
        if (not isinstance(scope, str) or scope not in {"resource", "scope", "span", "event", "link"}
                or not isinstance(key, str) or not key):
            raise ContractError("retained field scope or key is invalid")
        _reject_line_breaks(key, "retained field key must not contain a newline")
        if (scope, key) in seen:
            raise ContractError("required retained fields must be unique")
        seen.add((scope, key))
        result.append(RetainedField(scope, key, preserve_value))
    return tuple(result)


def _string_list(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ContractError(f"{field} must be a list of non-empty strings")
    for item in value:
        _reject_line_breaks(item, f"{field} must not contain a newline")
    if len(set(value)) != len(value):
        raise ContractError(f"{field} must not contain duplicates")
    return tuple(value)


def _reject_reportable_canary_values(
    canaries: tuple[Canary, ...],
    retained: tuple[RetainedField, ...],
    keys: tuple[str, ...],
    key_prefixes: tuple[str, ...],
    paths: tuple[str, ...],
) -> None:
    reportable = (*keys, *key_prefixes, *paths, *(field.key for field in retained))
    if any(canary.value in value for canary in canaries for value in reportable):
        raise ContractError("report-visible contract fields must not contain canary values")


def _parse_limits(value: Any) -> tuple[int, int, int]:
    if not isinstance(value, dict) or set(value) - {"max_input_bytes", "max_nesting", "max_batch_files"}:
        raise ContractError("limits contains unsupported fields")
    max_bytes = value.get("max_input_bytes", DEFAULT_MAX_INPUT_BYTES)
    max_nesting = value.get("max_nesting", DEFAULT_MAX_NESTING)
    max_batch_files = value.get("max_batch_files", DEFAULT_MAX_BATCH_FILES)
    if type(max_bytes) is not int or not 1_024 <= max_bytes <= 50_000_000:
        raise ContractError("limits.max_input_bytes must be an integer from 1024 to 50000000")
    if type(max_nesting) is not int or not 2 <= max_nesting <= 1_000:
        raise ContractError("limits.max_nesting must be an integer from 2 to 1000")
    if type(max_batch_files) is not int or not 1 <= max_batch_files <= 10_000:
        raise ContractError("limits.max_batch_files must be an integer from 1 to 10000")
    return max_bytes, max_nesting, max_batch_files
