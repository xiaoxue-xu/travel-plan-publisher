#!/usr/bin/env python3
"""Locate a user's canonical travel-preference document without storing it.

The registry is deliberately small and local-only.  It contains a document
locator, never preference values, credentials, raw conversations, or provider
runtime configuration.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import parse_qsl, urlsplit


SCHEMA_VERSION = "1.0"
DEFAULT_REGISTRY_RELATIVE_PATH = (
    Path(".config") / "travel-plan-publisher" / "preference-registry.json"
)
PLATFORMS = {"local", "notion", "feishu"}
REGISTRY_FIELDS = {
    "schema_version",
    "platform",
    "resource_id",
    "display_url",
    "profile_id",
    "updated_at",
}
REQUIRED_REGISTRY_FIELDS = REGISTRY_FIELDS - {"display_url"}
PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
REMOTE_RESOURCE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,256}$")
CONTROL_CHARACTER_RE = re.compile(r"[\x00-\x1f\x7f]")
JWT_RE = re.compile(
    r"^[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}$"
)
CREDENTIAL_VALUE_RES = (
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
SENSITIVE_QUERY_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "key",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "session",
    "session_token",
    "sig",
    "signature",
    "token",
}
DISPLAY_HOST_SUFFIXES = {
    "notion": ("notion.com", "notion.so", "notion.site"),
    "feishu": ("feishu.cn", "larksuite.com", "larkoffice.com"),
}
MAX_REGISTRY_BYTES = 64 * 1024


class RegistryError(ValueError):
    """A safe, user-facing registry validation error."""


class JsonArgumentParser(argparse.ArgumentParser):
    """Keep invalid CLI input machine-readable instead of printing usage text."""

    def error(self, message: str) -> None:
        raise RegistryError(message)


def default_registry_path(home: Path | None = None) -> Path:
    """Return the default registry location for the active user."""

    return (home or Path.home()).expanduser() / DEFAULT_REGISTRY_RELATIVE_PATH


def _absolute_path(path: Path) -> Path:
    expanded = path.expanduser()
    if not expanded.is_absolute():
        expanded = Path.cwd() / expanded
    # abspath is intentionally lexical: resolve() would hide a target symlink.
    return Path(os.path.abspath(str(expanded)))


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _contains_credential(value: str) -> bool:
    stripped = value.strip()
    return bool(JWT_RE.fullmatch(stripped)) or any(
        pattern.search(stripped) for pattern in CREDENTIAL_VALUE_RES
    )


def _require_string(value: Any, field: str, *, maximum: int) -> str:
    if not isinstance(value, str):
        raise RegistryError(f"{field} must be a string")
    if value != value.strip() or not value:
        raise RegistryError(f"{field} must be a non-empty trimmed string")
    if len(value) > maximum:
        raise RegistryError(f"{field} exceeds the maximum length")
    if CONTROL_CHARACTER_RE.search(value):
        raise RegistryError(f"{field} contains a control character")
    return value


def _validate_platform(value: Any) -> str:
    platform = _require_string(value, "platform", maximum=16)
    if platform not in PLATFORMS:
        raise RegistryError("platform must be one of: local, notion, feishu")
    return platform


def _validate_profile_id(value: Any) -> str:
    profile_id = _require_string(value, "profile_id", maximum=64)
    if not PROFILE_ID_RE.fullmatch(profile_id):
        raise RegistryError("profile_id must be a portable identifier")
    return profile_id


def _validate_resource_id(value: Any, platform: str) -> str:
    maximum = 4096 if platform == "local" else 256
    resource_id = _require_string(value, "resource_id", maximum=maximum)
    if _contains_credential(resource_id):
        raise RegistryError("resource_id resembles a credential and cannot be stored")
    if platform == "local":
        expanded = Path(resource_id).expanduser()
        if not expanded.is_absolute():
            raise RegistryError("local resource_id must be an absolute path")
        return str(expanded)
    if not REMOTE_RESOURCE_ID_RE.fullmatch(resource_id):
        raise RegistryError(
            "remote resource_id must be an opaque document identifier, not a URL"
        )
    return resource_id


def _host_matches(hostname: str, suffixes: tuple[str, ...]) -> bool:
    hostname = hostname.rstrip(".").casefold()
    return any(hostname == suffix or hostname.endswith("." + suffix) for suffix in suffixes)


def _validate_display_url(value: Any, platform: str) -> str:
    display_url = _require_string(value, "display_url", maximum=2048)
    if _contains_credential(display_url):
        raise RegistryError("display_url contains credential-like data")
    parsed = urlsplit(display_url)
    if parsed.scheme.casefold() != "https" or not parsed.hostname:
        raise RegistryError("display_url must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise RegistryError("display_url cannot contain user information")
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        normalized = key.strip().casefold().replace("-", "_")
        if normalized in SENSITIVE_QUERY_KEYS:
            raise RegistryError("display_url cannot contain credential query parameters")
    expected_hosts = DISPLAY_HOST_SUFFIXES.get(platform)
    if expected_hosts and not _host_matches(parsed.hostname, expected_hosts):
        raise RegistryError(f"display_url host does not match platform {platform}")
    return display_url


def _validate_timestamp(value: Any) -> str:
    timestamp = _require_string(value, "updated_at", maximum=64)
    normalized = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise RegistryError("updated_at must be a valid RFC 3339 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise RegistryError("updated_at must include a timezone")
    return timestamp


def validate_registration(value: Any) -> dict[str, str]:
    """Validate and normalize an on-disk schema 1.0 registry record."""

    if not isinstance(value, dict):
        raise RegistryError("registry root must be a JSON object")
    fields = set(value)
    missing = REQUIRED_REGISTRY_FIELDS - fields
    unknown = fields - REGISTRY_FIELDS
    if missing:
        raise RegistryError("registry is missing required fields: " + ", ".join(sorted(missing)))
    if unknown:
        raise RegistryError("registry contains unsupported fields: " + ", ".join(sorted(unknown)))
    if value.get("schema_version") != SCHEMA_VERSION:
        raise RegistryError("schema_version must be 1.0")
    platform = _validate_platform(value.get("platform"))
    registration: dict[str, str] = {
        "schema_version": SCHEMA_VERSION,
        "platform": platform,
        "resource_id": _validate_resource_id(value.get("resource_id"), platform),
        "profile_id": _validate_profile_id(value.get("profile_id")),
        "updated_at": _validate_timestamp(value.get("updated_at")),
    }
    if "display_url" in value:
        registration["display_url"] = _validate_display_url(
            value.get("display_url"), platform
        )
    return registration


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RegistryError("registry JSON contains duplicate object keys")
        result[key] = value
    return result


def _target_info(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RegistryError("registry path cannot be inspected") from exc
    if path.is_symlink() or not stat.S_ISREG(info.st_mode):
        raise RegistryError("registry path must be a regular file and cannot be a symlink")
    return info


def _validate_parent(path: Path, *, create: bool) -> None:
    parent = path.parent
    try:
        info = parent.lstat()
    except FileNotFoundError:
        if not create:
            return
        try:
            parent.mkdir(parents=True, mode=0o700)
            info = parent.lstat()
        except OSError as exc:
            raise RegistryError("registry directory cannot be created") from exc
    except OSError as exc:
        raise RegistryError("registry directory cannot be inspected") from exc
    if parent.is_symlink() or not stat.S_ISDIR(info.st_mode):
        raise RegistryError("registry directory must be a real directory, not a symlink")
    if create:
        try:
            parent.chmod(0o700)
        except OSError as exc:
            raise RegistryError("registry directory permissions cannot be secured") from exc


def read_registration(path: Path) -> dict[str, str] | None:
    """Read the canonical locator, returning None when it is not configured."""

    registry_path = _absolute_path(path)
    _validate_parent(registry_path, create=False)
    info = _target_info(registry_path)
    if info is None:
        return None
    try:
        parent_mode = stat.S_IMODE(registry_path.parent.lstat().st_mode)
    except OSError as exc:
        raise RegistryError("registry directory cannot be inspected") from exc
    if parent_mode != 0o700:
        raise RegistryError("registry directory permissions must be 0700")
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise RegistryError("registry file permissions must be 0600")
    try:
        if info.st_size > MAX_REGISTRY_BYTES:
            raise RegistryError("registry file exceeds the size limit")
        raw = registry_path.read_text(encoding="utf-8")
        value = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except RegistryError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RegistryError("registry file is not valid UTF-8 JSON") from exc
    return validate_registration(value)


def _fsync_directory(path: Path) -> None:
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        descriptor = os.open(str(path), flags)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_atomic(path: Path, value: Mapping[str, str]) -> None:
    registry_path = _absolute_path(path)
    _validate_parent(registry_path, create=True)
    _target_info(registry_path)
    content = json.dumps(
        value, ensure_ascii=False, indent=2, sort_keys=True, separators=(",", ": ")
    ) + "\n"
    descriptor = -1
    temporary: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".preference-registry-",
            suffix=".tmp",
            dir=str(registry_path.parent),
        )
        temporary = Path(temporary_name)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary), str(registry_path))
        temporary = None
        registry_path.chmod(0o600)
        _fsync_directory(registry_path.parent)
    except OSError as exc:
        raise RegistryError("registry could not be written atomically") from exc
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if temporary is not None:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def set_registration(
    path: Path,
    *,
    platform: str,
    resource_id: str,
    profile_id: str,
    display_url: str | None = None,
) -> tuple[dict[str, str], bool]:
    """Set a locator atomically; an identical set is a no-op."""

    registry_path = _absolute_path(path)
    candidate: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "platform": platform,
        "resource_id": resource_id,
        "profile_id": profile_id,
        "updated_at": _now(),
    }
    if display_url is not None:
        candidate["display_url"] = display_url
    registration = validate_registration(candidate)
    # Secure an existing override directory before reading from it; this also
    # lets a subsequent identical set repair directory permissions safely.
    _validate_parent(registry_path, create=True)
    existing = read_registration(registry_path)
    comparable_fields = ("platform", "resource_id", "profile_id", "display_url")
    if existing is not None and all(
        existing.get(field) == registration.get(field) for field in comparable_fields
    ):
        return existing, False
    _write_atomic(registry_path, registration)
    return registration, True


def clear_registration(path: Path) -> bool:
    """Atomically remove the registry entry; return whether a file changed."""

    registry_path = _absolute_path(path)
    _validate_parent(registry_path, create=False)
    info = _target_info(registry_path)
    if info is None:
        return False
    try:
        registry_path.unlink()
        _fsync_directory(registry_path.parent)
    except OSError as exc:
        raise RegistryError("registry could not be cleared atomically") from exc
    return True


def safe_status(registration: Mapping[str, str] | None) -> dict[str, Any]:
    """Summarize configuration without returning either locator value."""

    if registration is None:
        return {"status": "not_configured", "schema_version": SCHEMA_VERSION}
    return {
        "status": "configured",
        "schema_version": SCHEMA_VERSION,
        "platform": registration["platform"],
        "profile_id": registration["profile_id"],
        "updated_at": registration["updated_at"],
        "display_url_configured": "display_url" in registration,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry",
        type=Path,
        default=None,
        help="override the private locator registry path",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    status_parser = subparsers.add_parser(
        "status", help="report configuration without locator values"
    )
    get_parser = subparsers.add_parser(
        "get", help="return the canonical document locator"
    )
    set_parser = subparsers.add_parser("set", help="store a canonical document locator")
    set_parser.add_argument("--platform", required=True, choices=sorted(PLATFORMS))
    set_parser.add_argument("--resource-id", required=True)
    set_parser.add_argument("--profile-id", required=True)
    set_parser.add_argument("--display-url")
    clear_parser = subparsers.add_parser(
        "clear", help="remove the canonical document locator"
    )
    # Accept the override before or after the command.  SUPPRESS preserves a
    # value already parsed by the top-level parser.
    for command_parser in (status_parser, get_parser, set_parser, clear_parser):
        command_parser.add_argument(
            "--registry",
            dest="registry",
            type=Path,
            default=argparse.SUPPRESS,
            help=argparse.SUPPRESS,
        )
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        path = _absolute_path(args.registry or default_registry_path())
        if args.command == "status":
            payload = safe_status(read_registration(path))
        elif args.command == "get":
            registration = read_registration(path)
            payload = (
                {"status": "not_configured", "schema_version": SCHEMA_VERSION}
                if registration is None
                else {"status": "configured", "canonical": registration}
            )
        elif args.command == "set":
            registration, changed = set_registration(
                path,
                platform=args.platform,
                resource_id=args.resource_id,
                profile_id=args.profile_id,
                display_url=args.display_url,
            )
            payload = safe_status(registration)
            payload["changed"] = changed
        else:
            changed = clear_registration(path)
            payload = (
                {"status": "cleared", "schema_version": SCHEMA_VERSION, "changed": True}
                if changed
                else {
                    "status": "not_configured",
                    "schema_version": SCHEMA_VERSION,
                    "changed": False,
                }
            )
    except RegistryError as exc:
        payload = {"status": "error", "errors": [str(exc)]}
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
