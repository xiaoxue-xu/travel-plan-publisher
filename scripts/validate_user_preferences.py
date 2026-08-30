#!/usr/bin/env python3
"""Validate a private, external travel-preference profile.

The validator deliberately has no discovery or persistence behavior.  It only
validates the JSON document explicitly supplied by the caller, which keeps
real user data outside the Skill package and makes the validation safe to use
for local, Notion, and Feishu adapters.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlparse, urlsplit


SCHEMA_VERSION = "1.0"
TOP_LEVEL_FIELDS = {
    "schema_version",
    "profile_id",
    "revision",
    "updated_at",
    "semantic_hash",
    "canonical",
    "prompt_policy",
    "preferences",
}
CANONICAL_PLATFORMS = {"local", "notion", "feishu"}
PROMPT_MODES = {"ask", "never"}
PREFERENCE_STATUSES = {"active", "superseded", "deleted"}
SENSITIVITIES = {"ordinary", "sensitive"}
CONFIRMATION_MODES = {"individual", "batch"}
PRIORITIES = {"must", "prefer", "avoid"}
STABILITIES = {"stable", "reviewable"}

PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
REMOTE_RESOURCE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,256}$")
CONTROL_CHARACTER_RE = re.compile(r"[\x00-\x1f\x7f]")
JWT_RE = re.compile(
    r"^[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}$"
)

# These fields have no legitimate place in a preference profile.  Rejecting
# them by key is more reliable than trying to redact a credential afterwards.
CREDENTIAL_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "authorization",
    "client_secret",
    "cookie",
    "credential",
    "credentials",
    "password",
    "passwd",
    "private_key",
    "refresh_token",
    "secret",
    "session_token",
    "token",
}
RAW_CONVERSATION_KEYS = {
    "chat_history",
    "conversation",
    "conversation_history",
    "dialogue",
    "dialogue_history",
    "message_history",
    "raw_conversation",
    "raw_dialogue",
    "raw_message",
    "raw_text",
    "source_message",
    "transcript",
    "verbatim_quote",
}
SENSITIVE_QUERY_KEYS = CREDENTIAL_KEYS | {
    "key",
    "private_key",
    "session",
    "signature",
    "sig",
}
CREDENTIAL_VALUE_RES = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}\b", re.I),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?:^|\n)\s*Cookie\s*:\s*\S+", re.I),
)
RAW_CONVERSATION_RE = re.compile(
    r"(?:^|\n)\s*(?:user|assistant|system|用户|助手|系统)\s*[:：].+?"
    r"(?:\n)\s*(?:user|assistant|system|用户|助手|系统)\s*[:：]",
    re.I | re.S,
)
RESOURCE_CREDENTIAL_RES = (
    re.compile(r"^sk-[A-Za-z0-9_-]+$", re.I),
    re.compile(r"^(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]+$", re.I),
    re.compile(r"^xox[baprs]-[A-Za-z0-9-]{10,}$", re.I),
    re.compile(r"^AKIA[0-9A-Z]{16}$"),
    re.compile(r"^AIza[0-9A-Za-z_-]{20,}$"),
    re.compile(r"^Bearer\s+\S+$", re.I),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", re.I),
    re.compile(
        r"(?:^|[?&#;\s])(?:api[_-]?key|access[_-]?token|refresh[_-]?token|"
        r"authorization|credential|password|private[_-]?key|secret|session[_-]?token)\s*[=:]",
        re.I,
    ),
)
DISPLAY_HOST_SUFFIXES = {
    "notion": ("notion.com", "notion.so", "notion.site"),
    "feishu": ("feishu.cn", "larksuite.com", "larkoffice.com"),
}

FULL_PREFERENCE_REQUIRED = {
    "id",
    "category",
    "key",
    "statement",
    "scope",
    "priority",
    "stability",
    "sensitivity",
    "status",
    "confirmation",
    "updated_at",
    "review_after",
    "supersedes",
}
FULL_PREFERENCE_ALLOWED = FULL_PREFERENCE_REQUIRED | {"superseded_by"}
DELETED_TOMBSTONE_FIELDS = {"id", "status", "deleted_at"}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def error(self, location: str, message: str) -> None:
        self.errors.append(f"{location}: {message}")

    def warn(self, location: str, message: str) -> None:
        self.warnings.append(f"{location}: {message}")

    @property
    def ok(self) -> bool:
        return not self.errors

    def payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "status": "pass" if self.ok else "fail",
            "errors": self.errors,
            "warnings": self.warnings,
        }
        if self.metrics:
            payload["metrics"] = self.metrics
        return payload


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _object(value: Any, location: str, report: Report) -> dict[str, Any]:
    if not isinstance(value, dict):
        report.error(location, "must be an object")
        return {}
    return value


def _array(value: Any, location: str, report: Report) -> list[Any]:
    if not isinstance(value, list):
        report.error(location, "must be an array")
        return []
    return value


def _validate_fields(
    obj: dict[str, Any],
    *,
    required: set[str],
    allowed: set[str],
    location: str,
    report: Report,
) -> None:
    for field_name in sorted(required - set(obj)):
        report.error(f"{location}.{field_name}", "missing required field")
    for field_name in sorted(set(obj) - allowed):
        report.error(f"{location}.{field_name}", "field is not allowed by schema 1.0")


def _validate_timestamp(value: Any, location: str, report: Report) -> bool:
    if not _is_nonempty_string(value):
        report.error(location, "must be a non-empty RFC 3339 timestamp")
        return False
    text = str(value).strip()
    try:
        parsed = dt.datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        report.error(location, "must be a valid RFC 3339 timestamp")
        return False
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        report.error(location, "must include a timezone offset or Z")
        return False
    return True


def _validate_date(value: Any, location: str, report: Report) -> bool:
    if value is None:
        return True
    if not _is_nonempty_string(value):
        report.error(location, "must be null or an ISO 8601 date")
        return False
    try:
        dt.date.fromisoformat(str(value))
    except ValueError:
        report.error(location, "must be null or an ISO 8601 date")
        return False
    return True


def _normalized_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _walk(value: Any, location: str = "profile") -> Iterable[tuple[str, Any]]:
    yield location, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _walk(child, f"{location}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{location}[{index}]")


def _url_contains_credential(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if _normalized_key(key) in SENSITIVE_QUERY_KEYS:
            return True
    return False


def _contains_resource_credential(value: str) -> bool:
    stripped = value.strip()
    return bool(JWT_RE.fullmatch(stripped)) or any(
        pattern.search(stripped) for pattern in RESOURCE_CREDENTIAL_RES
    )


def _validate_locator_string(
    value: Any,
    location: str,
    report: Report,
    *,
    maximum: int,
) -> str | None:
    if not isinstance(value, str):
        report.error(location, "must be a string")
        return None
    if not value or value != value.strip():
        report.error(location, "must be a non-empty trimmed string")
        return None
    if len(value) > maximum:
        report.error(location, "exceeds the maximum length")
        return None
    if CONTROL_CHARACTER_RE.search(value):
        report.error(location, "contains a control character")
        return None
    return value


def _host_matches(hostname: str, suffixes: tuple[str, ...]) -> bool:
    normalized = hostname.rstrip(".").casefold()
    return any(
        normalized == suffix or normalized.endswith("." + suffix)
        for suffix in suffixes
    )


def _validate_canonical_resource_id(
    value: Any, platform: Any, report: Report
) -> None:
    maximum = 4096 if platform == "local" else 256
    resource_id = _validate_locator_string(
        value,
        "profile.canonical.resource_id",
        report,
        maximum=maximum,
    )
    if resource_id is None:
        return
    if _contains_resource_credential(resource_id):
        report.error(
            "profile.canonical.resource_id",
            "resembles a credential and cannot be stored",
        )
        return
    if platform == "local":
        if not Path(resource_id).expanduser().is_absolute():
            report.error(
                "profile.canonical.resource_id",
                "local resource_id must be an absolute path",
            )
        return
    if platform in {"notion", "feishu"} and not REMOTE_RESOURCE_ID_RE.fullmatch(
        resource_id
    ):
        report.error(
            "profile.canonical.resource_id",
            "remote resource_id must be a 6-256 character opaque document identifier, not a URL",
        )


def _validate_canonical_display_url(
    value: Any, platform: Any, report: Report
) -> None:
    display_url = _validate_locator_string(
        value,
        "profile.canonical.display_url",
        report,
        maximum=2048,
    )
    if display_url is None:
        return
    if _contains_resource_credential(display_url):
        report.error(
            "profile.canonical.display_url",
            "contains credential-like data",
        )
        return
    try:
        parsed = urlsplit(display_url)
    except ValueError:
        report.error(
            "profile.canonical.display_url",
            "must be an absolute HTTPS URL",
        )
        return
    if parsed.scheme.casefold() != "https" or not parsed.hostname:
        report.error(
            "profile.canonical.display_url",
            "must be an absolute HTTPS URL",
        )
        return
    if parsed.username is not None or parsed.password is not None:
        report.error(
            "profile.canonical.display_url",
            "cannot contain user information",
        )
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        normalized = key.strip().casefold().replace("-", "_")
        if normalized in SENSITIVE_QUERY_KEYS:
            report.error(
                "profile.canonical.display_url",
                "cannot contain credential query parameters",
            )
            break
    expected_hosts = DISPLAY_HOST_SUFFIXES.get(platform)
    if expected_hosts and not _host_matches(parsed.hostname, expected_hosts):
        report.error(
            "profile.canonical.display_url",
            f"host does not match platform {platform}",
        )


def _validate_no_forbidden_content(profile: Any, report: Report) -> None:
    for location, value in _walk(profile):
        key = location.rsplit(".", 1)[-1]
        if "[" not in key:
            normalized = _normalized_key(key)
            if normalized in CREDENTIAL_KEYS:
                report.error(location, "credential fields must not be stored")
            if normalized in RAW_CONVERSATION_KEYS:
                report.error(location, "raw conversation fields must not be stored")
        if not isinstance(value, str):
            continue
        if any(pattern.search(value) for pattern in CREDENTIAL_VALUE_RES):
            report.error(location, "credential-like value must not be stored")
        if _url_contains_credential(value):
            report.error(location, "URL must not contain credential query parameters")
        if RAW_CONVERSATION_RE.search(value):
            report.error(location, "raw conversation text must not be stored")


def _normalize_semantic(value: Any) -> Any:
    """Normalize maps and set-like arrays for a platform-neutral fingerprint."""

    if isinstance(value, dict):
        return {key: _normalize_semantic(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        normalized = [_normalize_semantic(item) for item in value]
        return sorted(
            normalized,
            key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
    return value


def preference_semantic_payload(profile: dict[str, Any]) -> dict[str, Any]:
    """Return only fields whose meaning must match across platform mirrors."""

    prompt_policy = profile.get("prompt_policy")
    prompt_mode = prompt_policy.get("mode") if isinstance(prompt_policy, dict) else None
    semantic_preferences: list[dict[str, Any]] = []
    preferences = profile.get("preferences")
    if isinstance(preferences, list):
        for record in preferences:
            if not isinstance(record, dict):
                semantic_preferences.append({"invalid_record": record})
                continue
            if record.get("status") == "deleted":
                semantic_preferences.append(
                    {"id": record.get("id"), "status": "deleted"}
                )
                continue
            fields = (
                "id",
                "category",
                "key",
                "statement",
                "scope",
                "priority",
                "stability",
                "sensitivity",
                "status",
                "review_after",
                "supersedes",
                "superseded_by",
            )
            semantic_preferences.append(
                {field_name: record.get(field_name) for field_name in fields if field_name in record}
            )
    payload = {
        "schema_version": profile.get("schema_version"),
        "profile_id": profile.get("profile_id"),
        "revision": profile.get("revision"),
        "prompt_policy": {"mode": prompt_mode},
        "preferences": semantic_preferences,
    }
    return _normalize_semantic(payload)


def preference_semantic_hash(profile: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 fingerprint for profile semantics."""

    payload = preference_semantic_payload(profile)
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(serialized).hexdigest()


def _validate_confirmation(
    value: Any,
    location: str,
    report: Report,
    *,
    sensitive: bool,
) -> None:
    confirmation = _object(value, location, report)
    if not isinstance(value, dict):
        return
    _validate_fields(
        confirmation,
        required={"mode", "confirmed_at"},
        allowed={"mode", "confirmed_at"},
        location=location,
        report=report,
    )
    mode = confirmation.get("mode")
    if mode not in CONFIRMATION_MODES:
        report.error(f"{location}.mode", "must be individual or batch")
    if sensitive and mode != "individual":
        report.error(f"{location}.mode", "sensitive preference requires individual confirmation")
    _validate_timestamp(confirmation.get("confirmed_at"), f"{location}.confirmed_at", report)


def _validate_scope(value: Any, location: str, report: Report) -> dict[str, Any]:
    scope = _object(value, location, report)
    for key, child in scope.items():
        if not _is_nonempty_string(key):
            report.error(location, "scope keys must be non-empty strings")
        if isinstance(child, (dict, list)):
            continue
        if child is None or isinstance(child, (str, int, float, bool)):
            continue
        report.error(f"{location}.{key}", "scope values must be JSON-compatible")
    return scope


def _validate_full_preference(
    record: dict[str, Any], location: str, report: Report
) -> None:
    _validate_fields(
        record,
        required=FULL_PREFERENCE_REQUIRED,
        allowed=FULL_PREFERENCE_ALLOWED,
        location=location,
        report=report,
    )
    preference_id = record.get("id")
    if not _is_nonempty_string(preference_id) or not IDENTIFIER_RE.fullmatch(str(preference_id)):
        report.error(f"{location}.id", "must be a stable opaque identifier")
    for field_name in ("category", "statement"):
        if not _is_nonempty_string(record.get(field_name)):
            report.error(f"{location}.{field_name}", "must be a non-empty string")
    key = record.get("key")
    if not _is_nonempty_string(key) or not KEY_RE.fullmatch(str(key)):
        report.error(f"{location}.key", "must use lower_snake_case")
    _validate_scope(record.get("scope"), f"{location}.scope", report)
    if record.get("priority") not in PRIORITIES:
        report.error(f"{location}.priority", "must be must, prefer, or avoid")
    stability = record.get("stability")
    if stability not in STABILITIES:
        report.error(f"{location}.stability", "must be stable or reviewable")
    sensitivity = record.get("sensitivity")
    if sensitivity not in SENSITIVITIES:
        report.error(f"{location}.sensitivity", "must be ordinary or sensitive")
    _validate_confirmation(
        record.get("confirmation"),
        f"{location}.confirmation",
        report,
        sensitive=sensitivity == "sensitive",
    )
    _validate_timestamp(record.get("updated_at"), f"{location}.updated_at", report)
    review_after_valid = _validate_date(
        record.get("review_after"), f"{location}.review_after", report
    )
    if stability == "stable" and record.get("review_after") is not None:
        report.error(f"{location}.review_after", "stable preference must use null")
    if stability == "reviewable" and review_after_valid and record.get("review_after") is None:
        report.error(f"{location}.review_after", "reviewable preference requires a review date")
    supersedes = _array(record.get("supersedes"), f"{location}.supersedes", report)
    if any(not _is_nonempty_string(item) for item in supersedes):
        report.error(f"{location}.supersedes", "must contain only preference IDs")
    if len(set(supersedes)) != len(supersedes):
        report.error(f"{location}.supersedes", "must not contain duplicate IDs")
    status = record.get("status")
    if status == "superseded":
        if not _is_nonempty_string(record.get("superseded_by")):
            report.error(f"{location}.superseded_by", "superseded record requires successor ID")
    elif "superseded_by" in record:
        report.error(f"{location}.superseded_by", "only superseded records may set this field")


def _validate_preference_records(
    preferences: list[Any], report: Report
) -> None:
    records_by_id: dict[str, dict[str, Any]] = {}
    active_slots: dict[tuple[str, str], str] = {}
    for index, value in enumerate(preferences):
        location = f"preferences[{index}]"
        record = _object(value, location, report)
        if not isinstance(value, dict):
            continue
        status = record.get("status")
        if status not in PREFERENCE_STATUSES:
            report.error(f"{location}.status", "must be active, superseded, or deleted")
        if status == "deleted":
            _validate_fields(
                record,
                required=DELETED_TOMBSTONE_FIELDS,
                allowed=DELETED_TOMBSTONE_FIELDS,
                location=location,
                report=report,
            )
            preference_id = record.get("id")
            if not _is_nonempty_string(preference_id) or not IDENTIFIER_RE.fullmatch(str(preference_id)):
                report.error(f"{location}.id", "must be a stable opaque identifier")
            _validate_timestamp(record.get("deleted_at"), f"{location}.deleted_at", report)
        else:
            _validate_full_preference(record, location, report)

        preference_id = record.get("id")
        if _is_nonempty_string(preference_id):
            if preference_id in records_by_id:
                report.error(f"{location}.id", "preference ID must be unique")
            else:
                records_by_id[str(preference_id)] = record

        if status == "active" and _is_nonempty_string(record.get("key")):
            normalized_scope = json.dumps(
                _normalize_semantic(record.get("scope")),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            slot = (str(record["key"]), normalized_scope)
            previous = active_slots.get(slot)
            if previous is not None:
                report.error(
                    location,
                    f"active key+scope conflicts with {previous}",
                )
            elif _is_nonempty_string(preference_id):
                active_slots[slot] = str(preference_id)

    known_ids = set(records_by_id)
    for preference_id, record in records_by_id.items():
        for predecessor in record.get("supersedes", []):
            if isinstance(predecessor, str) and predecessor not in known_ids:
                report.error(
                    f"preferences[{preference_id}].supersedes",
                    f"unknown preference ID {predecessor}",
                )
            if predecessor == preference_id:
                report.error(
                    f"preferences[{preference_id}].supersedes",
                    "record must not supersede itself",
                )
        successor = record.get("superseded_by")
        if isinstance(successor, str) and successor not in known_ids:
            report.error(
                f"preferences[{preference_id}].superseded_by",
                f"unknown preference ID {successor}",
            )
        if successor == preference_id:
            report.error(
                f"preferences[{preference_id}].superseded_by",
                "record must not supersede itself",
            )


def validate_profile(profile: Any) -> Report:
    """Validate one parsed preference profile without reading or writing files."""

    report = Report()
    _validate_no_forbidden_content(profile, report)
    root = _object(profile, "profile", report)
    if not isinstance(profile, dict):
        return report
    _validate_fields(
        root,
        required=TOP_LEVEL_FIELDS,
        allowed=TOP_LEVEL_FIELDS,
        location="profile",
        report=report,
    )
    if root.get("schema_version") != SCHEMA_VERSION:
        report.error("profile.schema_version", f"must be {SCHEMA_VERSION}")
    profile_id = root.get("profile_id")
    if not _is_nonempty_string(profile_id) or not PROFILE_ID_RE.fullmatch(str(profile_id)):
        report.error(
            "profile.profile_id",
            "must be a portable 1-64 character identifier using letters, numbers, dot, underscore, or hyphen",
        )
    revision = root.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        report.error("profile.revision", "must be an integer greater than or equal to 1")
    _validate_timestamp(root.get("updated_at"), "profile.updated_at", report)

    canonical_value = root.get("canonical")
    canonical = _object(canonical_value, "profile.canonical", report)
    if isinstance(canonical_value, dict):
        _validate_fields(
            canonical,
            required={"platform", "resource_id"},
            allowed={"platform", "resource_id", "display_url"},
            location="profile.canonical",
            report=report,
        )
        platform = canonical.get("platform")
        if platform not in CANONICAL_PLATFORMS:
            report.error("profile.canonical.platform", "must be local, notion, or feishu")
        _validate_canonical_resource_id(
            canonical.get("resource_id"), platform, report
        )
        if "display_url" in canonical:
            _validate_canonical_display_url(
                canonical.get("display_url"), platform, report
            )

    prompt_policy_value = root.get("prompt_policy")
    prompt_policy = _object(prompt_policy_value, "profile.prompt_policy", report)
    if isinstance(prompt_policy_value, dict):
        _validate_fields(
            prompt_policy,
            required={"mode", "updated_at"},
            allowed={"mode", "updated_at", "confirmation"},
            location="profile.prompt_policy",
            report=report,
        )
        mode = prompt_policy.get("mode")
        if mode not in PROMPT_MODES:
            report.error("profile.prompt_policy.mode", "must be ask or never")
        _validate_timestamp(
            prompt_policy.get("updated_at"), "profile.prompt_policy.updated_at", report
        )
        if mode == "never":
            if "confirmation" not in prompt_policy:
                report.error(
                    "profile.prompt_policy.confirmation",
                    "never mode requires individual user confirmation",
                )
            else:
                _validate_confirmation(
                    prompt_policy.get("confirmation"),
                    "profile.prompt_policy.confirmation",
                    report,
                    sensitive=True,
                )
        elif "confirmation" in prompt_policy:
            _validate_confirmation(
                prompt_policy.get("confirmation"),
                "profile.prompt_policy.confirmation",
                report,
                sensitive=False,
            )

    preferences = _array(root.get("preferences"), "profile.preferences", report)
    _validate_preference_records(preferences, report)

    computed_hash = preference_semantic_hash(root)
    provided_hash = root.get("semantic_hash")
    if not isinstance(provided_hash, str) or not HASH_RE.fullmatch(provided_hash):
        report.error("profile.semantic_hash", "must use sha256:<64 lowercase hex>")
    elif provided_hash != computed_hash:
        report.error("profile.semantic_hash", "does not match the profile semantics")

    counts = {status: 0 for status in sorted(PREFERENCE_STATUSES)}
    sensitive_count = 0
    for record in preferences:
        if not isinstance(record, dict):
            continue
        status = record.get("status")
        if status in counts:
            counts[status] += 1
        if record.get("sensitivity") == "sensitive" and status != "deleted":
            sensitive_count += 1
    report.metrics = {
        "schema_version": root.get("schema_version"),
        "profile_id": root.get("profile_id"),
        "revision": root.get("revision"),
        "preference_counts": counts,
        "sensitive_preferences": sensitive_count,
        "computed_semantic_hash": computed_hash,
    }
    return report


def _load_json(path: str) -> Any:
    if path == "-":
        return json.load(sys.stdin)
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate_parser = subparsers.add_parser(
        "validate", help="validate one explicitly supplied preference-profile JSON file"
    )
    validate_parser.add_argument("profile", help="JSON path, or - for standard input")
    validate_parser.add_argument("--pretty", action="store_true", help="pretty-print the JSON report")
    args = parser.parse_args(argv)

    try:
        profile = _load_json(args.profile)
    except (OSError, json.JSONDecodeError) as exc:
        payload = {
            "status": "fail",
            "errors": [f"input: {exc}"],
            "warnings": [],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
        return 2

    report = validate_profile(profile)
    print(
        json.dumps(
            report.payload(),
            ensure_ascii=False,
            indent=2 if args.pretty else None,
            sort_keys=True,
        )
    )
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
