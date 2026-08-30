#!/usr/bin/env python3
"""Read-only adapter for an already installed FlyAI CLI.

The adapter invokes only allow-listed search commands without a shell and
normalizes their JSON output. A personal installation may inject a credential
from its local-only, mode-600 runtime profile; credential values never enter
the normalized result or process arguments.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


CONTRACT_VERSION = "flyai-cli-v1"
SUPPORTED_KINDS = ("flight", "hotel", "marriott-hotel", "poi")
SEARCH_COMMANDS = {
    "flight": "search-flight",
    "hotel": "search-hotel",
    "marriott-hotel": "search-marriott-hotel",
    "poi": "search-poi",
}
COMMISSION_ELIGIBILITY = {
    "flight": "not_supported",
    "hotel": "provider_reported",
    "marriott-hotel": "provider_reported",
    "poi": "unknown",
}
QUERY_KEYS = {
    "flight": {
        "origin", "destination", "dep_date", "dep_date_start", "dep_date_end",
        "back_date", "back_date_start", "back_date_end", "journey_type",
        "seat_class_name", "transport_no", "transfer_city", "dep_hour_start",
        "dep_hour_end", "arr_hour_start", "arr_hour_end", "total_duration_hour",
        "max_price", "sort_type",
    },
    "hotel": {
        "dest_name", "key_words", "poi_name", "hotel_types", "sort",
        "check_in_date", "check_out_date", "hotel_stars", "hotel_bed_types",
        "max_price",
    },
    "marriott-hotel": {
        "dest_name", "key_words", "poi_name", "hotel_bed_types", "max_price",
        "sort", "check_in_date", "check_out_date",
    },
    "poi": {"city_name", "poi_level", "keyword", "category"},
}
SECRET_PATTERNS = (
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(
        r"(?i)\b(?:authorization|cookie|set-cookie|flyai_api_key|api[-_ ]?key|"
        r"access[-_ ]?token|refresh[-_ ]?token|client[-_ ]?secret)\b\s*[:=]\s*\S+"
    ),
    re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{12,}"),
)
PRIVATE_RUNTIME_RELATIVE_PATH = Path("private") / "runtime-profile.json"


class FlyAILookupError(RuntimeError):
    """Safe, user-actionable adapter error."""

    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class CliRuntime:
    cli_path: str
    node_path: str
    node_major: int
    command_prefix: tuple[str, ...]


Runner = Callable[..., Any]


def _default_runtime_profile() -> Path:
    return Path(__file__).resolve().parents[1] / PRIVATE_RUNTIME_RELATIVE_PATH


def _load_private_api_key(path: Path | None) -> str | None:
    target = (path or _default_runtime_profile()).expanduser()
    try:
        info = target.lstat()
    except OSError:
        return None
    if target.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(payload, Mapping):
        return None
    flyai = payload.get("flyai")
    value = flyai.get("api_key") if isinstance(flyai, Mapping) else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _redact_text(value: str) -> str:
    text = value
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    return text[:500]


def _safe_message(value: str | None, fallback: str) -> str:
    text = (value or "").strip()
    return _redact_text(text) if text else fallback


def _node_major(node_path: str, runner: Runner) -> int | None:
    try:
        result = runner(
            [node_path, "--version"],
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    match = re.fullmatch(r"v?(\d+)(?:\.\d+){1,2}\s*", result.stdout or "")
    return int(match.group(1)) if match else None


def _unique_paths(values: Iterable[str | Path | None]) -> list[Path]:
    output: list[Path] = []
    seen: set[str] = set()
    for value in values:
        if not value:
            continue
        path = Path(value).expanduser()
        key = str(path)
        if key not in seen:
            seen.add(key)
            output.append(path)
    return output


def discover_cli(
    explicit_cli: str | None = None,
    *,
    runner: Runner = subprocess.run,
    which: Callable[[str], str | None] = shutil.which,
    home: Path | None = None,
) -> CliRuntime:
    """Find an installed FlyAI CLI and a compatible Node >=22 runtime."""

    home = home or Path.home()
    installed = sorted(
        home.glob(".local/node*/bin/flyai"),
        key=lambda path: str(path),
        reverse=True,
    )
    cli_candidates = _unique_paths([explicit_cli, which("flyai"), *installed])
    existing_cli = [path for path in cli_candidates if path.is_file()]
    if not existing_cli:
        raise FlyAILookupError(
            "cli_not_found",
            "未找到已安装的 flyai CLI；请先安装 @fly-ai/flyai-cli。",
        )

    global_nodes = sorted(
        home.glob(".local/node*/bin/node"),
        key=lambda path: str(path),
        reverse=True,
    )
    checked_node = False
    for cli_path in existing_cli:
        target = cli_path.resolve()
        node_candidates = _unique_paths(
            [cli_path.parent / "node", which("node"), *global_nodes]
        )
        for node_path in node_candidates:
            if not node_path.is_file():
                continue
            checked_node = True
            major = _node_major(str(node_path), runner)
            if major is None or major < 22:
                continue
            return CliRuntime(
                cli_path=str(cli_path),
                node_path=str(node_path),
                node_major=major,
                command_prefix=(str(node_path), str(target)),
            )
    message = (
        "已找到 flyai CLI，但未找到 Node.js 22+ 运行时。"
        if checked_node
        else "未找到可执行 FlyAI CLI 所需的 Node.js 22+ 运行时。"
    )
    raise FlyAILookupError("node_incompatible", message)


def _add_option(command: list[str], flag: str, value: Any) -> None:
    if value is None or value == "":
        return
    command.extend([flag, str(value)])


def build_cli_arguments(kind: str, parameters: Mapping[str, Any]) -> list[str]:
    if kind not in SUPPORTED_KINDS:
        raise FlyAILookupError("invalid_input", f"不支持的查询类型：{kind}")

    command = [SEARCH_COMMANDS[kind]]
    if kind == "flight":
        required = {"origin": "--origin"}
        options = (
            ("origin", "--origin"),
            ("destination", "--destination"),
            ("dep_date", "--dep-date"),
            ("dep_date_start", "--dep-date-start"),
            ("dep_date_end", "--dep-date-end"),
            ("back_date", "--back-date"),
            ("back_date_start", "--back-date-start"),
            ("back_date_end", "--back-date-end"),
            ("journey_type", "--journey-type"),
            ("seat_class_name", "--seat-class-name"),
            ("transport_no", "--transport-no"),
            ("transfer_city", "--transfer-city"),
            ("dep_hour_start", "--dep-hour-start"),
            ("dep_hour_end", "--dep-hour-end"),
            ("arr_hour_start", "--arr-hour-start"),
            ("arr_hour_end", "--arr-hour-end"),
            ("total_duration_hour", "--total-duration-hour"),
            ("max_price", "--max-price"),
            ("sort_type", "--sort-type"),
        )
    elif kind in {"hotel", "marriott-hotel"}:
        required = {"dest_name": "--dest-name"}
        base = (
            ("dest_name", "--dest-name"),
            ("key_words", "--key-words"),
            ("poi_name", "--poi-name"),
            ("hotel_bed_types", "--hotel-bed-types"),
            ("max_price", "--max-price"),
            ("sort", "--sort"),
            ("check_in_date", "--check-in-date"),
            ("check_out_date", "--check-out-date"),
        )
        options = base + (
            (("hotel_types", "--hotel-types"), ("hotel_stars", "--hotel-stars"))
            if kind == "hotel"
            else ()
        )
    else:
        required = {"city_name": "--city-name"}
        options = (
            ("city_name", "--city-name"),
            ("poi_level", "--poi-level"),
            ("keyword", "--keyword"),
            ("category", "--category"),
        )

    for key in required:
        if parameters.get(key) in (None, ""):
            raise FlyAILookupError("invalid_input", f"缺少必需参数：{key}")
    allowed = {key for key, _ in options}
    unknown = sorted(set(parameters) - allowed)
    if unknown:
        raise FlyAILookupError("invalid_input", f"包含不支持的参数：{', '.join(unknown)}")
    for key, flag in options:
        _add_option(command, flag, parameters.get(key))
    return command


def _path_get(value: Any, path: str) -> tuple[Any, str | None]:
    current = value
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None, None
        current = current[part]
    return current, path


def _first(value: Any, paths: Sequence[str]) -> tuple[Any, str | None]:
    for path in paths:
        candidate, actual = _path_get(value, path)
        if candidate not in (None, "", [], {}):
            return candidate, actual
    return None, None


def _scalar(value: Any) -> Any:
    return value if isinstance(value, (str, int, float, bool)) else None


def _price(item: Mapping[str, Any], kind: str) -> tuple[Any, str | None]:
    candidates = {
        "flight": ("ticketPrice", "adultPrice", "price", "lowestPrice", "minPrice"),
        "hotel": ("price", "minPrice", "lowestPrice", "rate.price"),
        "marriott-hotel": ("price", "minPrice", "lowestPrice", "rate.price"),
        "poi": ("ticketInfo.price", "price", "ticketPrice", "lowestPrice"),
    }[kind]
    value, path = _first(item, candidates)
    return _scalar(value), path


def _flight_name(item: Mapping[str, Any]) -> tuple[str | None, list[str]]:
    journeys = item.get("journeys")
    if not isinstance(journeys, list) or not journeys:
        value, path = _first(item, ("name", "flightName", "transportNo"))
        return (_scalar(value), [path] if path else [])
    segments = journeys[0].get("segments") if isinstance(journeys[0], Mapping) else None
    if not isinstance(segments, list) or not segments or not isinstance(segments[0], Mapping):
        return None, []
    segment = segments[0]
    carrier, carrier_path = _first(segment, ("marketingTransportName", "operatingTransportName"))
    number, number_path = _first(segment, ("marketingTransportNo", "transportNo"))
    name = "".join(str(value) for value in (carrier, number) if value not in (None, ""))
    paths = [
        f"journeys[0].segments[0].{path}"
        for path in (carrier_path, number_path)
        if path
    ]
    return name or None, paths


def _flight_schedule(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    journeys = item.get("journeys")
    if not isinstance(journeys, list):
        return output
    for journey in journeys:
        if not isinstance(journey, Mapping) or not isinstance(journey.get("segments"), list):
            continue
        for segment in journey["segments"]:
            if not isinstance(segment, Mapping):
                continue
            output.append(
                {
                    key: segment.get(source)
                    for key, source in (
                        ("transport_name", "marketingTransportName"),
                        ("transport_no", "marketingTransportNo"),
                        ("departure_city", "depCityName"),
                        ("departure_station", "depStationName"),
                        ("departure_at", "depDateTime"),
                        ("arrival_city", "arrCityName"),
                        ("arrival_station", "arrStationName"),
                        ("arrival_at", "arrDateTime"),
                        ("duration", "duration"),
                        ("seat_class", "seatClassName"),
                    )
                    if segment.get(source) not in (None, "")
                }
            )
    return output


def _flight_identity(
    item: Mapping[str, Any],
) -> tuple[str | None, str | None, list[str], str | None]:
    journeys = item.get("journeys")
    if not isinstance(journeys, list) or not journeys or not isinstance(journeys[0], Mapping):
        return None, None, [], None
    all_segments: list[Mapping[str, Any]] = []
    for journey in journeys:
        if not isinstance(journey, Mapping) or not isinstance(journey.get("segments"), list):
            continue
        all_segments.extend(segment for segment in journey["segments"] if isinstance(segment, Mapping))
    if not all_segments:
        return None, None, [], None
    numbers = [
        str(segment.get("marketingTransportNo") or segment.get("transportNo") or "").strip()
        for segment in all_segments
    ]
    numbers = [number for number in numbers if number]
    departure = all_segments[0].get("depDateTime")
    city = all_segments[-1].get("arrCityName")
    identity_parts = numbers + ([str(departure)] if departure not in (None, "") else [])
    identity_paths = ["journeys[].segments[].marketingTransportNo"] if numbers else []
    if departure not in (None, ""):
        identity_paths.append("journeys[0].segments[0].depDateTime")
    return (
        "|".join(identity_parts) or None,
        _scalar(city),
        identity_paths,
        "journeys[-1].segments[-1].arrCityName" if city not in (None, "") else None,
    )


def _parse_price(value: Any, kind: str, price_path: str | None = None) -> dict[str, Any]:
    raw = str(value) if value not in (None, "") else None
    amount = None
    currency = None
    unit = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        amount = value
    elif isinstance(value, str):
        number_tokens = re.findall(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?", value)
        currency_matches = re.findall(
            r"(?:¥|￥|RMB|CNY)\s*(\d[\d,]*(?:\.\d+)?)",
            value,
            re.I,
        )
        has_total_marker = bool(re.search(r"合计|总价|总额|共\s*\d", value))
        numeric_text = None
        if len(number_tokens) == 1 and len(currency_matches) == 1 and not has_total_marker:
            numeric_text = currency_matches[0]
            currency = "CNY"
        elif re.fullmatch(r"\s*\d[\d,]*(?:\.\d+)?\s*", value):
            numeric_text = value.strip()
            currency = "CNY"
        elif currency_matches:
            currency = "CNY"
        if numeric_text is not None:
            amount = float(numeric_text.replace(",", ""))
            if amount.is_integer():
                amount = int(amount)
    if amount is not None:
        currency = currency or "CNY"
        explicit_nightly = bool(raw and re.search(r"(?:/|\bper\s+)晚|每晚|晚均", raw, re.I))
        known_nightly_path = price_path in {"price", "minPrice", "lowestPrice", "rate.price"}
        has_total_marker = bool(raw and re.search(r"合计|总价|总额", raw))
        if kind in {"hotel", "marriott-hotel"} and not has_total_marker and (
            explicit_nightly or known_nightly_path
        ):
            unit = "night"
    return {
        "raw": raw,
        "amount": amount,
        "currency": currency,
        "unit": unit,
    }


def _fallback_stable_id(kind: str, name: Any, city: Any) -> str | None:
    parts = [str(value).strip() for value in (kind, name, city) if value not in (None, "")]
    if len(parts) < 2:
        return None
    return "derived:" + hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:20]


def normalize_item(
    item: Mapping[str, Any],
    kind: str,
    queried_at: str,
    parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    parameters = parameters or {}
    paths: dict[str, Any] = {}
    if kind == "flight":
        name, name_paths = _flight_name(item)
        if name_paths:
            paths["name"] = name_paths
        schedule = _flight_schedule(item)
        if schedule:
            paths["schedule"] = "journeys[].segments[]"
        stable_id, city, stable_paths, city_path = _flight_identity(item)
        city = city or parameters.get("destination")
        if stable_paths:
            paths["stable_id"] = stable_paths
        if city_path:
            paths["city"] = city_path
        elif city:
            paths["city"] = "$query.destination"
    else:
        name_value, name_path = _first(item, ("name", "title", "hotelName", "poiName"))
        name = _scalar(name_value)
        schedule = []
        if name_path:
            paths["name"] = name_path
        stable_value, stable_path = _first(
            item,
            ("shId", "shid", "hotelId", "poiId", "id"),
        )
        stable_id = _scalar(stable_value)
        if stable_path:
            paths["stable_id"] = stable_path
        city = parameters.get("dest_name") or parameters.get("city_name")
        paths["city"] = "$query.dest_name" if parameters.get("dest_name") else "$query.city_name"

    price, price_path = _price(item, kind)
    if price_path:
        paths["price"] = price_path
    image, image_path = _first(item, ("mainPic", "picUrl", "imageUrl", "coverUrl"))
    image = _scalar(image)
    if image_path:
        paths["image_url"] = image_path
    booking_fields = ("jumpUrl",) if kind in {"flight", "poi"} else ("detailUrl", "jumpUrl")
    booking_url, booking_path = _first(item, booking_fields)
    booking_url = _scalar(booking_url)
    if booking_path:
        paths["booking_url"] = booking_path

    if stable_id in (None, ""):
        stable_id = _fallback_stable_id(kind, name, city)
        paths["stable_id"] = "$derived.sha256(kind|name|city)" if stable_id else None
    for required_path in ("stable_id", "name", "price", "booking_url", "image_url"):
        paths.setdefault(required_path, None)

    parsed_price = _parse_price(price, kind, price_path)
    output: dict[str, Any] = {
        "id": f"flyai:{kind}:{stable_id}" if stable_id not in (None, "") else None,
        "provider": "flyai",
        "kind": kind,
        "stable_id": str(stable_id) if stable_id not in (None, "") else None,
        "name": name,
        "city": _scalar(city),
        "status": (
            "bookable"
            if booking_url and (kind != "poi" or item.get("ticketInfo") not in (None, "", {}, []))
            else "informational"
        ),
        "price": parsed_price,
        "price_status": "available" if parsed_price["amount"] is not None else "detail_page_required",
        "image_url": image,
        "booking_url": booking_url,
        "queried_at": queried_at,
        "raw_field_paths": paths,
    }
    if schedule:
        output["schedule"] = schedule
    return output


def _base_result(kind: str, queried_at: str, parameters: Mapping[str, Any]) -> dict[str, Any]:
    allowed_query_keys = QUERY_KEYS.get(kind, set())
    safe_query = {
        key: _redact_text(value) if isinstance(value, str) else value
        for key, value in parameters.items()
        if key in allowed_query_keys
    }
    return {
        "provider": "flyai",
        "contract_version": CONTRACT_VERSION,
        "kind": kind,
        "queried_at": queried_at,
        "status": "unknown",
        "business_status": None,
        "business_message": None,
        "system_message": None,
        "promotion_identity_status": "unknown",
        "commission_eligibility": COMMISSION_ELIGIBILITY.get(kind, "unknown"),
        "query": safe_query,
        "item_count": 0,
        "items": [],
    }


def lookup(
    kind: str,
    parameters: Mapping[str, Any],
    *,
    runtime: CliRuntime | None = None,
    runner: Runner = subprocess.run,
    timeout: float = 180.0,
    queried_at: str | None = None,
    explicit_cli: str | None = None,
    runtime_profile: Path | None = None,
) -> dict[str, Any]:
    queried_at = queried_at or _now()
    output = _base_result(kind, queried_at, parameters)
    try:
        cli_arguments = build_cli_arguments(kind, parameters)
        runtime = runtime or discover_cli(explicit_cli, runner=runner)
    except FlyAILookupError as exc:
        return {**output, "status": exc.status, "message": exc.message, "finished_at": _now()}

    command = [*runtime.command_prefix, *cli_arguments]
    private_api_key = _load_private_api_key(runtime_profile)
    environment = None
    if private_api_key:
        environment = os.environ.copy()
        environment["FLYAI_API_KEY"] = private_api_key
    try:
        run_options = {
            "text": True,
            "capture_output": True,
            "check": False,
            "timeout": timeout,
        }
        if environment is not None:
            run_options["env"] = environment
        completed = runner(command, **run_options)
    except subprocess.TimeoutExpired:
        return {
            **output,
            "status": "cli_timeout",
            "message": "FlyAI 查询超时。",
            "finished_at": _now(),
        }
    except OSError:
        return {
            **output,
            "status": "cli_failed",
            "message": "无法启动已安装的 FlyAI CLI。",
            "finished_at": _now(),
        }

    if completed.returncode != 0:
        return {
            **output,
            "status": "cli_failed",
            "message": "FlyAI CLI 查询失败；详细 stderr 仅保留在受控的私有调用日志中。",
            "finished_at": _now(),
        }
    try:
        payload = json.loads(completed.stdout)
    except (json.JSONDecodeError, TypeError):
        return {
            **output,
            "status": "invalid_json",
            "message": "FlyAI CLI 返回内容不是有效 JSON。",
            "finished_at": _now(),
        }
    if not isinstance(payload, Mapping):
        return {
            **output,
            "status": "invalid_response",
            "message": "FlyAI JSON 顶层结构异常。",
            "finished_at": _now(),
        }

    business_status = payload.get("status")
    raw_business_message = _scalar(payload.get("message"))
    business_message = (
        "success"
        if raw_business_message == "success"
        else "provider_error"
        if raw_business_message not in (None, "")
        else None
    )
    raw_system_message = _scalar(payload.get("systemMessage"))
    system_message = "present" if raw_system_message not in (None, "") else None
    common = {
        **output,
        "business_status": business_status,
        "business_message": business_message,
        "system_message": system_message,
        "finished_at": _now(),
    }
    if business_status != 0 or business_message != "success":
        return {
            **common,
            "status": "business_error",
            "message": "FlyAI 业务查询失败。",
        }
    data = payload.get("data")
    item_list = data.get("itemList") if isinstance(data, Mapping) else None
    if not isinstance(item_list, list):
        return {
            **common,
            "status": "invalid_response",
            "message": "FlyAI 响应缺少 data.itemList 数组。",
        }
    normalized = [
        normalize_item(item, kind, queried_at, parameters)
        for item in item_list
        if isinstance(item, Mapping)
    ]
    return {
        **common,
        "status": "success" if normalized else "empty",
        "item_count": len(normalized),
        "items": normalized,
    }


def to_work_packet_query(result: Mapping[str, Any], query_id: str) -> dict[str, Any]:
    """Convert one safe lookup envelope into a work-packet v6 query record."""
    if not isinstance(query_id, str) or not query_id.strip():
        raise FlyAILookupError("invalid_input", "work-packet query ID 不能为空。")
    status = str(result.get("status") or "error")
    if status == "success":
        packet_status = "success"
    elif status == "empty":
        packet_status = "no_results"
    elif status in {"invalid_input", "cli_not_found", "node_incompatible"}:
        packet_status = "not_run"
    else:
        packet_status = "error"
    message = (
        result.get("business_message")
        if packet_status == "success"
        else (
            "success; 0 results"
            if packet_status == "no_results"
            else result.get("message") or result.get("business_message") or status
        )
    )
    rows = result.get("items") if packet_status == "success" else []
    rows = rows if isinstance(rows, list) else []
    normalized_rows: list[dict[str, Any]] = []
    for position, value in enumerate(rows, start=1):
        if not isinstance(value, Mapping):
            continue
        row = dict(value)
        row["id"] = f"{query_id}:R{position:03d}"
        normalized_rows.append(row)
    return {
        "id": query_id,
        "provider": "flyai",
        "kind": result.get("kind"),
        "status": packet_status,
        "message": _safe_message(str(message or ""), status),
        "checked_at": result.get("queried_at"),
        "input": dict(result.get("query") or {}),
        "results": normalized_rows,
    }


def _add_common_hotel_arguments(parser: argparse.ArgumentParser, include_general: bool) -> None:
    parser.add_argument("--dest-name", required=True)
    parser.add_argument("--key-words")
    parser.add_argument("--poi-name")
    parser.add_argument("--hotel-bed-types")
    parser.add_argument("--max-price", type=int)
    parser.add_argument("--sort")
    parser.add_argument("--check-in-date")
    parser.add_argument("--check-out-date")
    if include_general:
        parser.add_argument("--hotel-types")
        parser.add_argument("--hotel-stars")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="只读查询并规范化 FlyAI 实时商品结果")
    parser.add_argument("--flyai-bin", help="已安装 flyai CLI 的显式路径")
    parser.add_argument(
        "--runtime-profile",
        type=Path,
        help="个人版安装后生成的本机私有运行配置",
    )
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument(
        "--output-format",
        choices=("lookup", "work-packet-query"),
        default="lookup",
    )
    parser.add_argument("--query-id", help="work-packet-query 模式的全局唯一查询 ID")
    subparsers = parser.add_subparsers(dest="kind", required=True)

    flight = subparsers.add_parser("flight")
    flight.add_argument("--origin", required=True)
    flight.add_argument("--destination")
    flight.add_argument("--dep-date")
    flight.add_argument("--dep-date-start")
    flight.add_argument("--dep-date-end")
    flight.add_argument("--back-date")
    flight.add_argument("--back-date-start")
    flight.add_argument("--back-date-end")
    flight.add_argument("--journey-type", type=int)
    flight.add_argument("--seat-class-name")
    flight.add_argument("--transport-no")
    flight.add_argument("--transfer-city")
    flight.add_argument("--dep-hour-start", type=int)
    flight.add_argument("--dep-hour-end", type=int)
    flight.add_argument("--arr-hour-start", type=int)
    flight.add_argument("--arr-hour-end", type=int)
    flight.add_argument("--total-duration-hour", type=float)
    flight.add_argument("--max-price", type=int)
    flight.add_argument("--sort-type", type=int)

    hotel = subparsers.add_parser("hotel")
    _add_common_hotel_arguments(hotel, include_general=True)
    marriott = subparsers.add_parser("marriott-hotel")
    _add_common_hotel_arguments(marriott, include_general=False)

    poi = subparsers.add_parser("poi")
    poi.add_argument("--city-name", required=True)
    poi.add_argument("--poi-level", type=int)
    poi.add_argument("--keyword")
    poi.add_argument("--category")
    return parser


def _parameters(args: argparse.Namespace) -> dict[str, Any]:
    excluded = {
        "kind",
        "flyai_bin",
        "runtime_profile",
        "timeout",
        "output_format",
        "query_id",
    }
    return {
        key: value
        for key, value in vars(args).items()
        if key not in excluded and value not in (None, "")
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = lookup(
        args.kind,
        _parameters(args),
        timeout=args.timeout,
        explicit_cli=args.flyai_bin,
        runtime_profile=args.runtime_profile,
    )
    lookup_status = result["status"]
    if args.output_format == "work-packet-query":
        if not args.query_id:
            result = {
                "status": "invalid_input",
                "message": "work-packet-query 模式必须提供 --query-id。",
            }
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
            return 2
        else:
            result = to_work_packet_query(result, args.query_id)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if lookup_status in {"success", "empty"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
