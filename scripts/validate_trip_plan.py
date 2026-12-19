#!/usr/bin/env python3
"""Validate travel work-packet v6.0-v6.2 and deterministic platform renderings."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from materialize_image_assets import (
    ALLOWED_RIGHTS_STATUSES,
    MIME_EXTENSIONS,
    PUBLISH_SCOPES,
    ImageAssetError,
    validate_asset_contract,
)
from weather_lookup import WeatherLookupError, resolve_city, weather_emoji
from travel_details import FOOD, MEAL_LABEL, resolved_meals, validate_details
from trip_constraints import validate_constraints
from travel_prose import validate_reader_copy, validate_visible_copy
from route_maps import validate_route_maps


TOP_LEVEL_FIELDS = (
    "schema_version",
    "profile",
    "intake",
    "trip",
    "cities",
    "workflow",
    "research",
    "travel_inventory",
    "evidence",
    "places_database",
    "days",
    "decisions",
    "tips",
    "checklist",
    "expenses_database",
    "title",
    "sources_checked_at",
)
SECTION_ORDER = ["行程规划", "Tips", "地点收集", "check List", "支出"]
WEATHER_STATUSES = {
    "available",
    "omitted_no_date",
    "omitted_out_of_range",
    "omitted_past_date",
    "unavailable",
}
ALLOWED_CHANNELS = {
    "website",
    "wechat",
    "xiaohongshu",
    "flyai",
    "meituan",
    "amap",
}
ALLOWED_SOURCE_TYPES = {"official", "ugc", "commercial_inventory", "ranking"}
ALLOWED_EXPENSE_STATUS = {"待办", "已完成"}
SUPPORTED_PACKET_VERSIONS = {"6.0", "6.1", "6.2"}
PREFERENCE_SNAPSHOT_STATUSES = {"not_configured", "loaded", "unavailable"}
PREFERENCE_SOURCES = {"current_request", "user_document", "profile_default"}
PREFERENCE_PACKET_FORBIDDEN_KEYS = {
    "api_key",
    "candidate",
    "candidates",
    "canonical",
    "canonical_pointer",
    "cookie",
    "display_url",
    "password",
    "preference_document",
    "preferences",
    "raw_conversation",
    "registry",
    "registry_path",
    "resource_id",
    "token",
    "transcript",
}
PRIVATE_LOCATION_RE = re.compile(
    r"(?:^|\s)(?:/(?:Users|home)/[^\s]+|[A-Za-z]:\\Users\\[^\s]+|https?://\S+)",
    re.I,
)
MEAL_TYPES = set(MEAL_LABEL)
RESEARCH_TIERS = {"core", "standard", "transport_only"}
PLANNING_ROLES = {"scheduled", "fallback", "recommended"}
STRICT_RESEARCH_ROLES = {"scheduled", "fallback"}
PLANNING_ROLE_LABELS = {
    "scheduled": "已安排",
    "fallback": "备选",
    "recommended": "推荐",
}
UPDATE_SECTIONS = {
    "profile",
    "intake",
    "trip",
    "cities",
    "workflow",
    "research",
    "travel_inventory",
    "evidence",
    "places_database",
    "days",
    "decisions",
    "tips",
    "checklist",
    "expenses_database",
    "title",
    "sources_checked_at",
}
TRANSPORT_BOOKING_KINDS = {"flight", "train", "self_drive", "rental_car", "coach", "ferry", "other"}
TRANSPORT_BOOKING_STATUSES = {"planned", "booked", "completed", "cancelled"}
TRAVELER_ROLES = {"primary", "companion"}
IMAGE_BATCH_STATUSES = {"complete", "partial", "not_run"}
PURE_TRANSPORT_CATEGORIES = {"交通", "交通枢纽", "机场", "车站", "港口", "高速入口"}
RESEARCH_APPLICATION_TARGETS = {
    "tag",
    "guide",
    "parking",
    "selection",
    "timing",
    "meal",
    "lodging",
    "image",
}
XHS_PAGE_TYPES = {"note", "collection", "search", "profile"}
XHS_EXPERIENCE_BASES = {"firsthand", "pre_trip_list", "aggregation", "repost", "unknown"}
XHS_COMMENT_STATUSES = {"available_empty", "available_nonempty", "unavailable"}
XHS_ACCESS_SCOPES = {
    "public",
    "logged_in_browser",
    "logged_in_chrome_profile",
    "provider_session",
}
TIMELINE_FORBIDDEN = re.compile(r"选择理由|安排理由|为什么这样安排|Plan\s*B|备用路线|备选酒店|备选餐厅", re.I)
SIDEBAR_FORBIDDEN = re.compile(r"选择理由|安排理由|为什么这样安排|取舍|Plan\s*B", re.I)
PLACEHOLDER_RE = re.compile(r"\{\{[^{}]+\}\}|\{[A-Z][A-Z0-9_]*\}|\bTODO\b|xx:xx|\?\?\?|？？？", re.I)
TITLE_MARKETING_RE = re.compile(r"攻略大全|保姆级|说走就走|遇见美好|必打卡|网红打卡", re.I)
TITLE_METADATA_RE = re.compile(r"(?:\d+|一|二|三|四|五|六|七|八|九|十)[日天]游|自由行攻略|自驾攻略|行程规划", re.I)
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
URL_RE = re.compile(r"^https?://", re.I)
XHS_NOTE_URL_RE = re.compile(
    r"^https://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/[^/?#]+$",
    re.I,
)
REDBOOK_PROVIDER = "xiaohongshu-redbook"
REDBOOK_ADAPTER_VERSION = "0.8.1"
BROWSER_PROVIDER = "xiaohongshu-browser"
ORIGINAL_NOTE_PROVIDER_VERSIONS = {
    REDBOOK_PROVIDER: {REDBOOK_ADAPTER_VERSION},
    BROWSER_PROVIDER: {"browser-session-v1"},
}
ORIGINAL_NOTE_REQUIRED_CAPABILITIES = {"read", "snapshot"}
PRIVATE_XHS_SNAPSHOT_RE = re.compile(
    r"^research/xhs/[A-Za-z0-9._-]+/results/[A-Za-z0-9._-]+\.(?:json|md|html|png)$",
    re.I,
)
DIANDIAN_PROVIDER = "xiaohongshu-diandian"
DIANDIAN_ENTRY_URL = "https://www.xiaohongshu.com/ai_chat"
DISCOVERY_ASSISTANT_STATUSES = {"complete", "blocked_user_action", "user_overridden"}
DISCOVERY_SESSION_STATUSES = {"complete", "needs_refinement"}
DISCOVERY_SEARCH_DIMENSIONS = {
    "destination_landscape",
    "route_timing",
    "stay_food_logistics",
    "scenario_specific",
}
REQUIRED_DISCOVERY_DIMENSIONS = {
    "destination_landscape",
    "route_timing",
}
DISCOVERY_SEARCH_TOPICS = {
    "overview",
    "route",
    "lodging",
    "food",
    "parking",
    "ticket",
    "scenario",
}
DISCOVERY_TOPIC_DIMENSION = {
    "overview": "destination_landscape",
    "route": "route_timing",
    "lodging": "stay_food_logistics",
    "food": "stay_food_logistics",
    "parking": "stay_food_logistics",
    "ticket": "stay_food_logistics",
    "scenario": "scenario_specific",
}
DISCOVERY_QUERY_DIALOGUE_RE = re.compile(
    r"请|帮我|告诉我|回答|整理(?:一下)?|有哪些|有什么|如何|怎么|是否|可不可以|推荐一下"
)
DISCOVERY_QUERY_MIN_CHARS = 2
DISCOVERY_QUERY_MAX_CHARS = 20
INVENTORY_KINDS = {"flight", "hotel", "marriott-hotel", "poi"}
INVENTORY_QUERY_STATUSES = {"success", "no_results", "error", "not_run"}
INVENTORY_RESULT_STATUSES = {"bookable", "informational", "unavailable"}
IMAGE_SOURCE_KINDS = {"official", "xiaohongshu_ugc", "flyai_inventory"}
CREDENTIAL_KEY_WORDS = {
    "authorization",
    "cookie",
    "credential",
    "credentials",
    "password",
    "secret",
    "token",
}
PRIVATE_DIANDIAN_SNAPSHOT_RE = re.compile(
    r"^research/xhs/[A-Za-z0-9._-]+/diandian/[A-Za-z0-9._-]+\.(?:json|md|html|png)$",
    re.I,
)
PRIVATE_XHS_RECHECK_RECEIPT_RE = re.compile(
    r"^research/xhs/[A-Za-z0-9._-]+/rechecks/[A-Za-z0-9._-]+\.json$",
    re.I,
)
PLANNED_WEATHER_REFRESH_RE = re.compile(
    r"(?:(?:72|24)\s*(?:小时|h).{0,18}(?:天气|预报)|(?:天气|预报).{0,18}(?:72|24)\s*(?:小时|h))",
    re.I,
)
# These are specific forecast states, not generic runtime conditions such as
# "若现场出现持续降雨". A Tips trigger that asserts one of these
# states must link back to the exact day/city weather observations.
SPECIFIC_WEATHER_CONDITION_TERMS = (
    "雷阵雨",
    "雷暴",
    "雨夹雪",
    "暴雪",
    "大雪",
    "中雪",
    "小雪",
    "暴雨",
    "大雨",
    "中雨",
    "小雨",
    "阵雨",
    "沙尘",
    "扬沙",
    "多云",
    "雾",
    "霾",
    "阴",
    "晴",
)
GENERIC_IMAGE_CONTEXT_RE = re.compile(
    r"路线环境|路线提示图?|地区提示图?|区域上下文|"
    r"同一?(?:区域|场域)(?:环境|上下文|图)?|周边环境图?|泛路线图?",
    re.I,
)
XHS_IMAGE_HOST_RE = re.compile(r"(?:^|\.)(?:xhscdn\.com|xiaohongshu\.com)$", re.I)
COMMERCIAL_IMAGE_HOST_RE = re.compile(r"(?:^|\.)(?:alicdn\.com|alipic\.com)$", re.I)


@dataclass(frozen=True)
class ValidationContext:
    packet_dir: Path | None
    fixture_mode: bool = False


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
        payload = {
            "status": "pass" if self.ok else "fail",
            "errors": self.errors,
            "warnings": self.warnings,
        }
        if self.metrics:
            payload["metrics"] = self.metrics
        return payload


def _require_object(value: Any, location: str, report: Report) -> dict[str, Any]:
    if not isinstance(value, dict):
        report.error(location, "必须是 object")
        return {}
    return value


def _require_list(value: Any, location: str, report: Report) -> list[Any]:
    if not isinstance(value, list):
        report.error(location, "必须是 array")
        return []
    return value


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _legacy_role_refs(packet: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Return scheduled and fallback refs inferred from a v6.0/v6.1 packet."""
    scheduled: set[str] = set()
    fallback: set[str] = set()
    for day in packet.get("days", []):
        if not isinstance(day, dict):
            continue
        for event in day.get("timeline", []):
            if isinstance(event, dict) and event.get("place_ref"):
                scheduled.add(str(event["place_ref"]))
        sidebar = day.get("sidebar", {})
        if not isinstance(sidebar, dict):
            continue
        lodging = sidebar.get("lodging", {})
        if isinstance(lodging, dict):
            if lodging.get("place_ref"):
                scheduled.add(str(lodging["place_ref"]))
            alternative = lodging.get("alternative")
            if isinstance(alternative, dict) and alternative.get("place_ref"):
                fallback.add(str(alternative["place_ref"]))
        for meal in sidebar.get("meals", []):
            if not isinstance(meal, dict):
                continue
            if meal.get("place_ref"):
                scheduled.add(str(meal["place_ref"]))
            alternative = meal.get("alternative")
            if isinstance(alternative, dict) and alternative.get("place_ref"):
                fallback.add(str(alternative["place_ref"]))
    for decision in packet.get("decisions", []):
        if not isinstance(decision, dict):
            continue
        for alternative in decision.get("alternatives", []):
            if isinstance(alternative, dict) and alternative.get("place_ref"):
                fallback.add(str(alternative["place_ref"]))
    fallback -= scheduled
    return scheduled, fallback


def _planning_role(packet: dict[str, Any], place_id: str, place: dict[str, Any]) -> str:
    """Resolve a public place role while preserving v6.0/v6.1 semantics."""
    if packet.get("schema_version") == "6.2":
        role = str(place.get("planning_role") or "").strip()
        return role if role in PLANNING_ROLES else ""
    scheduled, fallback = _legacy_role_refs(packet)
    if place_id in scheduled:
        return "scheduled"
    if place_id in fallback:
        return "fallback"
    return "recommended"


def _place_refs_by_role(packet: dict[str, Any]) -> tuple[set[str], set[str]]:
    """Return references that make a place scheduled or a concrete fallback."""
    return _legacy_role_refs(packet)


def _credential_field_paths(value: Any, location: str) -> list[str]:
    """Return nested field paths whose key names indicate stored credentials."""
    matches: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            words = [
                word.casefold()
                for word in re.findall(
                    r"[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|\d+",
                    key_text,
                )
            ]
            joined = "".join(words)
            if (
                any(word in CREDENTIAL_KEY_WORDS for word in words)
                or joined.endswith("apikey")
                or joined.endswith("secretkey")
            ):
                matches.append(f"{location}.{key_text}")
            matches.extend(_credential_field_paths(child, f"{location}.{key_text}"))
    elif isinstance(value, list):
        for position, child in enumerate(value):
            matches.extend(_credential_field_paths(child, f"{location}[{position}]"))
    return matches


def _canonical_url(value: Any) -> str:
    if not _nonempty(value):
        return ""
    return value.strip().split("?", 1)[0].split("#", 1)[0].rstrip("/")


def _specific_weather_terms(value: Any) -> set[str]:
    """Return explicit forecast states while leaving generic runtime risks free-form."""
    text = str(value or "")
    return {term for term in SPECIFIC_WEATHER_CONDITION_TERMS if term in text}


def _url_host(value: Any) -> str:
    if not _nonempty(value):
        return ""
    try:
        return (urlparse(str(value).strip()).hostname or "").casefold()
    except ValueError:
        return ""


def _snapshot_path(snapshot_ref: str, context: ValidationContext) -> Path | None:
    if context.fixture_mode or context.packet_dir is None or not snapshot_ref:
        return None
    candidate = (context.packet_dir / snapshot_ref).resolve()
    if candidate != context.packet_dir and context.packet_dir not in candidate.parents:
        return None
    return candidate


def _validate_snapshot_ref(
    snapshot_ref: str,
    pattern: re.Pattern[str],
    location: str,
    contract_message: str,
    context: ValidationContext,
    report: Report,
) -> Path | None:
    """Validate a private snapshot path and return its delivery path when available."""
    if not pattern.match(snapshot_ref):
        report.error(location, contract_message)
        return None
    if context.fixture_mode:
        return None
    if context.packet_dir is None:
        report.error(location, "交付工作包验证必须传入 packet_path 以核验私有快照")
        return None
    path = _snapshot_path(snapshot_ref, context)
    if path is None:
        report.error(location, "快照必须位于工作包目录内")
        return None
    if not path.is_file():
        report.error(location, f"快照文件不存在: {snapshot_ref}")
        return None
    if path.stat().st_size <= 0:
        report.error(location, f"快照文件为空: {snapshot_ref}")
        return None
    return path


def _image_identity(image: dict[str, Any]) -> tuple[str, str] | None:
    """Return a stable cross-place image identity, preferring provider IDs."""
    source_image_id = str(image.get("source_image_id") or "").strip()
    if source_image_id:
        return "source_image_id", source_image_id
    asset = image.get("asset")
    asset_sha256 = str(asset.get("sha256") or "").strip() if isinstance(asset, dict) else ""
    if asset_sha256:
        return "asset_sha256", asset_sha256
    asset_ref = str(image.get("asset_ref") or "").strip()
    if asset_ref:
        return "asset_ref", Path(asset_ref).as_posix()
    source_url = _canonical_url(image.get("source_url"))
    if source_url:
        return "source_url", source_url
    return None


def _qualifying_xhs_note(item: dict[str, Any]) -> bool:
    return (
        item.get("claim_type") == "experience"
        and item.get("source_type") == "ugc"
        and item.get("channel") == "xiaohongshu"
        and item.get("page_type") == "note"
        and item.get("origin_kind") == "original_note"
        and item.get("body_read") is True
        and item.get("content_nature") == "natural_experience"
        and item.get("experience_basis", "firsthand") == "firsthand"
        and item.get("usage") == "support"
        and item.get("ugc_status") != "promotional"
        and _xhs_evidence_identity(item) is not None
    )


def _qualifying_xhs_image(item: dict[str, Any]) -> bool:
    return (
        item.get("claim_type") == "image"
        and item.get("source_type") == "ugc"
        and item.get("channel") == "xiaohongshu"
        and item.get("page_type") == "note"
        and item.get("origin_kind") == "original_note"
        and item.get("body_read") is True
        and item.get("content_nature") == "natural_experience"
        and item.get("experience_basis", "firsthand") == "firsthand"
        and item.get("usage") == "support"
        and item.get("ugc_status") != "promotional"
        and _xhs_evidence_identity(item) is not None
    )


def _xhs_note_id_from_url(value: Any) -> str:
    canonical = _canonical_url(value)
    match = re.match(
        r"^https://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/([^/?#]+)$",
        canonical,
        re.I,
    )
    return match.group(1) if match else ""


def _xhs_evidence_identity(item: dict[str, Any]) -> tuple[str, str] | None:
    audit = item.get("read_audit")
    if not isinstance(audit, dict):
        return None
    source_note_id = str(audit.get("source_note_id") or "").strip()
    canonical_url = _canonical_url(audit.get("canonical_url"))
    if not source_note_id or not canonical_url:
        return None
    return source_note_id, canonical_url


def _validate_xhs_recheck_receipt(
    item: dict[str, Any],
    audit: dict[str, Any],
    location: str,
    context: ValidationContext,
    report: Report,
) -> None:
    """Validate the optional Redbook reread receipt recorded on one note."""
    rechecked_at_value = audit.get("rechecked_at")
    receipt_ref_value = audit.get("recheck_receipt_ref")
    has_rechecked_at = rechecked_at_value is not None
    has_receipt_ref = receipt_ref_value is not None
    if not has_rechecked_at and not has_receipt_ref:
        return
    if not _nonempty(rechecked_at_value):
        report.error(f"{location}.read_audit.rechecked_at", "与 recheck_receipt_ref 成对记录")
    else:
        _parse_datetime(
            rechecked_at_value,
            f"{location}.read_audit.rechecked_at",
            report,
        )
    receipt_ref = str(receipt_ref_value or "")
    receipt_path = _validate_snapshot_ref(
        receipt_ref,
        PRIVATE_XHS_RECHECK_RECEIPT_RE,
        f"{location}.read_audit.recheck_receipt_ref",
        "必须引用 research/xhs/<job>/rechecks/<receipt>.json 私有回读回执",
        context,
        report,
    )
    if audit.get("provider") != REDBOOK_PROVIDER:
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "结构化后续回读回执使用 xiaohongshu-redbook Provider",
        )
    if receipt_path is None:
        return
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执必须是可解析的 UTF-8 JSON",
        )
        return
    if not isinstance(receipt, dict):
        report.error(f"{location}.read_audit.recheck_receipt_ref", "回读回执根节点必须是 object")
        return
    if receipt.get("provider") != REDBOOK_PROVIDER:
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            f"回读回执 provider 必须是 {REDBOOK_PROVIDER}",
        )
    if receipt.get("adapter_version") != audit.get("adapter_version"):
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执 adapter_version 必须与 evidence read_audit 一致",
        )
    if receipt.get("rechecked_at") != rechecked_at_value:
        report.error(
            f"{location}.read_audit.rechecked_at",
            "必须与回读回执的 rechecked_at 完全一致",
        )
    source_note_id = str(audit.get("source_note_id") or "").strip()
    notes = receipt.get("notes")
    if not isinstance(notes, list):
        report.error(f"{location}.read_audit.recheck_receipt_ref", "回读回执必须包含 notes 数组")
        return
    matches = [
        note
        for note in notes
        if isinstance(note, dict) and str(note.get("note_id") or "").strip() == source_note_id
    ]
    if len(matches) != 1:
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执必须且仅包含一条与 source_note_id 一致的笔记记录",
        )
        return
    receipt_note = matches[0]
    receipt_title = str(receipt_note.get("title") or "").strip()
    receipt_author = str(receipt_note.get("author") or "").strip()
    if not receipt_title:
        report.error(f"{location}.read_audit.recheck_receipt_ref", "回读回执笔记标题必填")
    if not receipt_author:
        report.error(f"{location}.read_audit.recheck_receipt_ref", "回读回执作者必填")
    elif receipt_author != str(item.get("publisher") or "").strip():
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执作者必须与 evidence.publisher 一致",
        )

    raw_snapshot_ref = str(audit.get("raw_snapshot_ref") or "")
    raw_snapshot_path = _snapshot_path(raw_snapshot_ref, context)
    if raw_snapshot_path is None or not raw_snapshot_path.is_file():
        return
    if raw_snapshot_path.suffix.casefold() not in {".json", ".md", ".html"}:
        report.error(
            f"{location}.read_audit.raw_snapshot_ref",
            "带回读回执的原帖使用可检索的 json/md/html 快照核验标题与作者",
        )
        return
    try:
        snapshot_text = raw_snapshot_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        snapshot_text = ""
    if raw_snapshot_path.suffix.casefold() == ".json" and snapshot_text:
        try:
            snapshot_text = json.dumps(
                json.loads(snapshot_text),
                ensure_ascii=False,
                sort_keys=True,
            )
        except json.JSONDecodeError:
            report.error(
                f"{location}.read_audit.raw_snapshot_ref",
                "带回读回执的 JSON 原帖快照必须可解析",
            )
    if receipt_title and receipt_title not in snapshot_text:
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执标题必须与原帖 raw_snapshot_ref 一致",
        )
    if receipt_author and receipt_author not in snapshot_text:
        report.error(
            f"{location}.read_audit.recheck_receipt_ref",
            "回读回执作者必须与原帖 raw_snapshot_ref 一致",
        )


def _validate_xhs_read_audit(
    item: dict[str, Any],
    location: str,
    seen_note_identities: dict[tuple[str, str, str], str],
    context: ValidationContext,
    report: Report,
) -> None:
    is_xhs = item.get("source_type") == "ugc" and item.get("channel") == "xiaohongshu"
    page_type = item.get("page_type")
    if "provider_audit" in item:
        report.error(
            f"{location}.provider_audit",
            "work-packet v6 使用统一 read_audit 记录原帖回读",
        )
    if not is_xhs:
        if "read_audit" in item:
            report.error(f"{location}.read_audit", "逐篇回读审计只用于小红书 UGC 证据")
        return
    expected_origin_kind = "original_note" if page_type == "note" else "discovery_surface"
    if item.get("origin_kind") != expected_origin_kind:
        report.error(
            f"{location}.origin_kind",
            f"必须是 {expected_origin_kind}",
        )
    if page_type != "note":
        if "read_audit" in item:
            report.error(f"{location}.read_audit", "发现页使用 discovery_surface 身份记录")
        return
    audit = _require_object(item.get("read_audit"), f"{location}.read_audit", report)
    provider = audit.get("provider")
    if provider not in ORIGINAL_NOTE_PROVIDER_VERSIONS:
        report.error(
            f"{location}.read_audit.provider",
            "必须使用已注册的原帖回读适配器",
        )
    adapter_version = audit.get("adapter_version")
    if provider in ORIGINAL_NOTE_PROVIDER_VERSIONS and adapter_version not in ORIGINAL_NOTE_PROVIDER_VERSIONS[provider]:
        report.error(
            f"{location}.read_audit.adapter_version",
            "必须与已注册适配器契约版本一致",
        )
    if audit.get("access_status") != "available":
        report.error(
            f"{location}.read_audit.access_status",
            "逐篇回读时必须记录 available",
        )
    for field_name in ("source_note_id", "canonical_url", "fetched_at", "raw_snapshot_ref"):
        if not _nonempty(audit.get(field_name)):
            report.error(f"{location}.read_audit.{field_name}", "必填")
    canonical_url = str(audit.get("canonical_url") or "")
    if canonical_url and canonical_url != _canonical_url(canonical_url):
        report.error(f"{location}.read_audit.canonical_url", "必须是不带 query 或 fragment 的规范化链接")
    if canonical_url and not XHS_NOTE_URL_RE.match(canonical_url):
        report.error(f"{location}.read_audit.canonical_url", "必须是小红书单篇笔记规范化链接")
    if canonical_url and _canonical_url(item.get("url")) != canonical_url:
        report.error(f"{location}.read_audit.canonical_url", "必须与证据 URL 的规范化身份一致")
    source_note_id = str(audit.get("source_note_id") or "")
    url_note_id = _xhs_note_id_from_url(canonical_url)
    if canonical_url and not url_note_id:
        report.error(f"{location}.read_audit.canonical_url", "链接必须解析出稳定笔记 ID")
    if source_note_id and source_note_id != url_note_id:
        report.error(f"{location}.read_audit.source_note_id", "必须与 canonical_url 中的笔记 ID 一致")
    if source_note_id and canonical_url:
        identity = (source_note_id, canonical_url, str(item.get("claim_type") or ""))
        previous = seen_note_identities.get(identity)
        if previous:
            report.error(
                f"{location}.read_audit",
                f"与 evidence[{previous}] 重复引用同一篇小红书笔记的同类 claim",
            )
        else:
            seen_note_identities[identity] = location[len("evidence["):-1]
    _parse_datetime(audit.get("fetched_at"), f"{location}.read_audit.fetched_at", report)
    if audit.get("link_verified_at") is not None:
        _parse_datetime(audit.get("link_verified_at"), f"{location}.read_audit.link_verified_at", report)
    raw_snapshot_ref = str(audit.get("raw_snapshot_ref") or "")
    if raw_snapshot_ref:
        _validate_snapshot_ref(
            raw_snapshot_ref,
            PRIVATE_XHS_SNAPSHOT_RE,
            f"{location}.read_audit.raw_snapshot_ref",
            "必须引用 research/xhs/<job>/results/<id>.<json|md|html|png> 私有快照",
            context,
            report,
        )
    _validate_xhs_recheck_receipt(item, audit, location, context, report)
    field_paths = _require_object(audit.get("field_paths"), f"{location}.read_audit.field_paths", report)
    for field_name in ("body", "author"):
        if not _nonempty(field_paths.get(field_name)):
            report.error(f"{location}.read_audit.field_paths.{field_name}", "必填")
    if not all(_nonempty(value) for value in field_paths.values()):
        report.error(f"{location}.read_audit.field_paths", "字段路径必须是非空字符串")


def _parse_date(value: Any, location: str, report: Report) -> dt.date | None:
    if not _nonempty(value):
        report.error(location, "必须是 YYYY-MM-DD")
        return None
    try:
        return dt.datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        report.error(location, "日期格式无效，必须是 YYYY-MM-DD")
        return None


def _parse_datetime(value: Any, location: str, report: Report, nullable: bool = False) -> dt.datetime | None:
    if value is None and nullable:
        return None
    if not _nonempty(value):
        report.error(location, "必须是带时区的 ISO 8601 日期时间")
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        report.error(location, "ISO 8601 日期时间无效")
        return None
    if parsed.tzinfo is None:
        report.error(location, "日期时间必须包含时区")
        return None
    return parsed


def _parse_time(value: Any, location: str, report: Report) -> int | None:
    if not _nonempty(value) or not TIME_RE.match(value):
        report.error(location, "必须是 HH:MM")
        return None
    hour, minute = value.split(":")
    return int(hour) * 60 + int(minute)


def _index_unique(rows: list[Any], location: str, report: Report) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for position, raw in enumerate(rows):
        row = _require_object(raw, f"{location}[{position}]", report)
        identifier = row.get("id")
        if not _nonempty(identifier):
            report.error(f"{location}[{position}].id", "缺少稳定 ID")
            continue
        if identifier in result:
            report.error(f"{location}[{position}].id", f"重复 ID: {identifier}")
        else:
            result[identifier] = row
    return result


def _refs(values: Any, index: dict[str, Any], location: str, report: Report) -> None:
    for position, value in enumerate(_require_list(values, location, report)):
        if value not in index:
            report.error(f"{location}[{position}]", f"引用不存在: {value}")


def _validate_profile(packet: dict[str, Any], report: Report) -> None:
    profile = _require_object(packet.get("profile"), "profile", report)
    if not _nonempty(profile.get("id")):
        report.error("profile.id", "必填")
    policy = _require_object(profile.get("output_policy"), "profile.output_policy", report)
    targets = _require_list(policy.get("targets"), "profile.output_policy.targets", report)
    allowed_targets = {"feishu", "notion", "local_markdown"}
    for position, target in enumerate(targets):
        if target not in allowed_targets:
            report.error(f"profile.output_policy.targets[{position}]", f"不支持的目标: {target}")
    if policy.get("source") not in {"user", "profile_default"}:
        report.error("profile.output_policy.source", "只能是 user 或 profile_default")

    intake = _require_object(packet.get("intake"), "intake", report)
    if intake.get("status") != "ready":
        report.error("intake.status", "发布前必须是 ready")
    lodging_status = intake.get("lodging_preference_status")
    allowed_lodging_statuses = {"provided", "profile_default", "not_applicable", "needs_user_input"}
    if packet.get("schema_version") in {"6.1", "6.2"}:
        allowed_lodging_statuses.add("user_document")
    if lodging_status not in allowed_lodging_statuses:
        report.error("intake.lodging_preference_status", "枚举值无效")
    if intake.get("lodging_required") and lodging_status == "needs_user_input":
        report.error("intake.lodging_preference_status", "需要住宿时必须先获得住宿偏好")
    if intake.get("lodging_required") and lodging_status == "not_applicable":
        report.error("intake.lodging_preference_status", "需要住宿时不能为 not_applicable")
    if intake.get("status") == "ready" and not targets:
        report.error("profile.output_policy.targets", "发布前必须已解析至少一个交付目标")

    if packet.get("schema_version") not in {"6.1", "6.2"}:
        return

    snapshot = _require_object(profile.get("preference_snapshot"), "profile.preference_snapshot", report)
    allowed_snapshot_keys = {
        "status",
        "profile_id",
        "revision",
        "loaded_at",
        "applied_preference_ids",
    }
    unexpected_snapshot_keys = sorted(set(snapshot) - allowed_snapshot_keys)
    for key in unexpected_snapshot_keys:
        report.error(
            f"profile.preference_snapshot.{key}",
            "工作包快照只保存不透明标识、修订号、载入时间与已应用偏好 ID",
        )
    status = snapshot.get("status")
    if status not in PREFERENCE_SNAPSHOT_STATUSES:
        report.error("profile.preference_snapshot.status", "枚举值无效")
    applied_ids = _require_list(
        snapshot.get("applied_preference_ids"),
        "profile.preference_snapshot.applied_preference_ids",
        report,
    )
    seen_applied_ids: set[str] = set()
    for position, preference_id in enumerate(applied_ids):
        location = f"profile.preference_snapshot.applied_preference_ids[{position}]"
        if not _nonempty(preference_id):
            report.error(location, "必须是非空偏好 ID")
        elif preference_id in seen_applied_ids:
            report.error(location, f"重复偏好 ID: {preference_id}")
        else:
            seen_applied_ids.add(preference_id)

    profile_id = snapshot.get("profile_id")
    revision = snapshot.get("revision")
    loaded_at = snapshot.get("loaded_at")
    if status == "loaded":
        if not _nonempty(profile_id):
            report.error("profile.preference_snapshot.profile_id", "loaded 状态必须保存不透明 profile_id")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
            report.error("profile.preference_snapshot.revision", "loaded 状态必须保存正整数修订号")
        _parse_datetime(loaded_at, "profile.preference_snapshot.loaded_at", report)
    elif status in {"not_configured", "unavailable"}:
        if profile_id is not None or revision is not None or loaded_at is not None:
            report.error(
                "profile.preference_snapshot",
                f"{status} 状态下 profile_id、revision 与 loaded_at 必须为 null",
            )
        if applied_ids:
            report.error(
                "profile.preference_snapshot.applied_preference_ids",
                f"{status} 状态下不应有已应用偏好 ID",
            )

    resolved = _require_object(profile.get("resolved_preferences"), "profile.resolved_preferences", report)

    def reject_private_profile_content(value: Any, location: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized_key = str(key).strip().casefold().replace("-", "_")
                child_location = f"{location}.{key}"
                if normalized_key in PREFERENCE_PACKET_FORBIDDEN_KEYS:
                    report.error(
                        child_location,
                        "工作包只保存本次生效偏好，不保存完整档案、canonical 指针、未确认候选或凭证",
                    )
                reject_private_profile_content(child, child_location)
        elif isinstance(value, list):
            for position, child in enumerate(value):
                reject_private_profile_content(child, f"{location}[{position}]")
        elif isinstance(value, str) and PRIVATE_LOCATION_RE.search(value):
            report.error(
                location,
                "工作包偏好不保存云文档 URL 或本机绝对路径",
            )

    reject_private_profile_content(resolved, "profile.resolved_preferences")
    referenced_ids: set[str] = set()
    for category, raw_value in resolved.items():
        location = f"profile.resolved_preferences.{category}"
        value = _require_object(raw_value, location, report)
        source = value.get("source")
        if source not in PREFERENCE_SOURCES:
            report.error(f"{location}.source", "只能是 current_request / user_document / profile_default")
        preference_ids = _require_list(value.get("preference_ids"), f"{location}.preference_ids", report)
        for position, preference_id in enumerate(preference_ids):
            id_location = f"{location}.preference_ids[{position}]"
            if not _nonempty(preference_id):
                report.error(id_location, "必须是非空偏好 ID")
                continue
            referenced_ids.add(preference_id)
        if source == "user_document":
            if status != "loaded":
                report.error(location, "来自 user_document 的偏好必须对应 loaded 快照")
            if not preference_ids:
                report.error(f"{location}.preference_ids", "来自 user_document 时必须引用已确认偏好 ID")
            unknown_ids = sorted(set(preference_ids) - seen_applied_ids)
            for preference_id in unknown_ids:
                report.error(id_location if len(preference_ids) == 1 else f"{location}.preference_ids", f"未在快照中声明已应用: {preference_id}")
        elif preference_ids:
            report.error(
                f"{location}.preference_ids",
                f"{source or '未知'} 来源不引用长期偏好 ID",
            )
    orphaned_ids = sorted(seen_applied_ids - referenced_ids)
    for preference_id in orphaned_ids:
        report.error(
            "profile.preference_snapshot.applied_preference_ids",
            f"已应用偏好 ID 未在 resolved_preferences 中使用: {preference_id}",
        )


def _validate_workflow(packet: dict[str, Any], report: Report) -> None:
    workflow = _require_object(packet.get("workflow"), "workflow", report)
    researched = _parse_datetime(workflow.get("research_completed_at"), "workflow.research_completed_at", report)
    planned = _parse_datetime(workflow.get("planned_at"), "workflow.planned_at", report)
    if researched and planned and researched > planned:
        report.error("workflow", "必须先完成调研，再完成规划")


def _validate_update_control(packet: dict[str, Any], report: Report) -> None:
    """Protect frozen sections during partial document updates."""
    if packet.get("schema_version") != "6.2":
        return
    control = _require_object(packet.get("update_control"), "update_control", report)
    mode = control.get("mode")
    if mode not in {"full", "partial"}:
        report.error("update_control.mode", "必须是 full 或 partial")
    allowed = _require_list(control.get("allowed_sections"), "update_control.allowed_sections", report)
    frozen = _require_list(control.get("frozen_sections"), "update_control.frozen_sections", report)
    for field_name, values in (("allowed_sections", allowed), ("frozen_sections", frozen)):
        if len(values) != len(set(values)):
            report.error(f"update_control.{field_name}", "章节不得重复")
        invalid = sorted(str(value) for value in values if value not in UPDATE_SECTIONS)
        if invalid:
            report.error(
                f"update_control.{field_name}",
                "包含不可识别的章节: " + ", ".join(invalid),
            )
    overlap = sorted(set(allowed) & set(frozen))
    if overlap:
        report.error("update_control", "可修改与冻结章节不得重叠: " + ", ".join(overlap))
    hashes = _require_object(
        control.get("baseline_section_sha256"),
        "update_control.baseline_section_sha256",
        report,
    )
    if mode == "partial":
        ids_by_section = _require_object(control.get("record_ids", {}), "update_control.record_ids", report)
        scopes = list(ids_by_section.items())
        if "day_ids" in control:
            scopes.append(("days", control["day_ids"]))
        if "days" in ids_by_section:
            report.error("update_control.record_ids", "日期范围请填写 day_ids")
        for section, ids in scopes:
            if section not in {"days", "places_database", "expenses_database"} or (ids and section not in allowed):
                report.error("update_control", "指定记录应属于允许修改的章节")
                continue
            rows = packet.get(section) if section == "days" else packet.get(section, {}).get("records")
            known_ids = {row.get("id") for row in (rows or []) if isinstance(row, dict)}
            if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in known_ids for i in ids):
                report.error("update_control", "请填写存在的日期或记录 ID")
    if mode == "full":
        if frozen or hashes:
            report.error("update_control", "full 更新使用空冻结集与空基线哈希")
        if set(allowed) != UPDATE_SECTIONS:
            report.error("update_control.allowed_sections", "full 更新声明全部可发布章节")
    elif mode == "partial":
        if not allowed:
            report.error("update_control.allowed_sections", "partial 更新至少允许一个章节")
        if not frozen:
            report.error("update_control.frozen_sections", "partial 更新至少冻结一个章节")
        if set(hashes) != set(frozen):
            report.error(
                "update_control.baseline_section_sha256",
                "partial 更新需为每个冻结章节保存基线哈希",
            )
    for section, digest in hashes.items():
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            report.error(
                f"update_control.baseline_section_sha256.{section}",
                "必须是 64 位小写 SHA-256",
            )
            continue
        if section in frozen:
            current_payload = json.dumps(
                packet.get(section),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            current_digest = hashlib.sha256(current_payload.encode("utf-8")).hexdigest()
            if current_digest != digest:
                report.error(
                    f"update_control.baseline_section_sha256.{section}",
                    "冻结章节已偏离确认时的基线内容",
                )


def _validate_trip_structure(
    packet: dict[str, Any], cities: dict[str, dict[str, Any]], report: Report
) -> None:
    """Validate traveler-specific routing without breaking legacy summaries."""
    trip = _require_object(packet.get("trip"), "trip", report)
    for field_name in ("origin_city_id",):
        ref = trip.get(field_name)
        if ref not in cities:
            report.error(f"trip.{field_name}", "必须引用 cities 中的城市")
    _refs(trip.get("destination_city_ids"), cities, "trip.destination_city_ids", report)
    travelers_value = trip.get("travelers")
    if packet.get("schema_version") != "6.2":
        if not (_nonempty(travelers_value) or isinstance(travelers_value, list)):
            report.error("trip.travelers", "必须记录同行人信息")
        return

    traveler_rows = _require_list(travelers_value, "trip.travelers", report)
    travelers = _index_unique(traveler_rows, "trip.travelers", report)
    if not travelers:
        report.error("trip.travelers", "v6.2 至少记录一位结构化旅行者")
    primary_count = 0
    for traveler_id, traveler in travelers.items():
        location = f"trip.travelers[{traveler_id}]"
        if not _nonempty(traveler.get("name")):
            report.error(f"{location}.name", "必填")
        role = traveler.get("role")
        if role not in TRAVELER_ROLES:
            report.error(f"{location}.role", "必须是 primary 或 companion")
        primary_count += int(role == "primary")
        for field_name in ("origin_city_id", "return_city_id"):
            if traveler.get(field_name) not in cities:
                report.error(f"{location}.{field_name}", "必须引用 cities 中的城市")
    if primary_count != 1:
        report.error("trip.travelers", "必须且只能有一位 primary 旅行者")

    bookings = _index_unique(
        _require_list(trip.get("transport_bookings"), "trip.transport_bookings", report),
        "trip.transport_bookings",
        report,
    )
    for booking_id, booking in bookings.items():
        location = f"trip.transport_bookings[{booking_id}]"
        if booking.get("kind") not in TRANSPORT_BOOKING_KINDS:
            report.error(f"{location}.kind", "交通类型枚举值无效")
        if booking.get("status") not in TRANSPORT_BOOKING_STATUSES:
            report.error(f"{location}.status", "交通预订状态枚举值无效")
        traveler_ids = _require_list(booking.get("traveler_ids"), f"{location}.traveler_ids", report)
        if not traveler_ids:
            report.error(f"{location}.traveler_ids", "至少关联一位旅行者")
        _refs(traveler_ids, travelers, f"{location}.traveler_ids", report)
        for field_name in ("departure_city_id", "arrival_city_id"):
            if booking.get(field_name) not in cities:
                report.error(f"{location}.{field_name}", "必须引用 cities 中的城市")
        departed = _parse_datetime(booking.get("depart_at"), f"{location}.depart_at", report)
        arrived = _parse_datetime(booking.get("arrive_at"), f"{location}.arrive_at", report)
        if departed and arrived and arrived < departed:
            report.error(location, "到达时间不得早于出发时间")


def _validate_evidence(
    packet: dict[str, Any], context: ValidationContext, report: Report
) -> dict[str, dict[str, Any]]:
    rows = _require_list(packet.get("evidence"), "evidence", report)
    index = _index_unique(rows, "evidence", report)
    seen_xhs_note_identities: dict[tuple[str, str, str], str] = {}
    rechecks = packet.get("tips", {}).get("recheck_items", []) if isinstance(packet.get("tips"), dict) else []
    for identifier, item in index.items():
        location = f"evidence[{identifier}]"
        for field_name in ("claim", "publisher", "url", "checked_at"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        if _nonempty(item.get("url")) and not URL_RE.match(item["url"]):
            report.error(f"{location}.url", "必须是可追溯的 HTTP(S) 链接")
        _parse_date(item.get("checked_at"), f"{location}.checked_at", report)
        if item.get("claim_type") not in {"fact", "experience", "image"}:
            report.error(f"{location}.claim_type", "只能是 fact / experience / image")
        if item.get("confidence") not in {"high", "medium", "low"}:
            report.error(f"{location}.confidence", "只能是 high / medium / low")
        source_type = item.get("source_type")
        channel = item.get("channel")
        if (
            source_type in {"assistant", "synthesis"}
            or channel in {"xiaohongshu-diandian", "diandian"}
            or item.get("provider") == DIANDIAN_PROVIDER
            or "点点" in str(item.get("publisher") or "").casefold()
            or "diandian" in str(item.get("publisher") or "").casefold()
        ):
            report.error(
                location,
                "点点回答应记录在 research.discovery_assistant；事实与体验 evidence 使用逐篇回读的原帖或官方来源",
            )
        if source_type not in ALLOWED_SOURCE_TYPES or channel not in ALLOWED_CHANNELS:
            if item.get("user_authorized_source") is not True:
                report.error(location, "默认来源范围外的证据必须标记 user_authorized_source=true")
        if source_type == "commercial_inventory" and channel != "flyai":
            report.error(location, "commercial_inventory 证据使用 flyai 渠道")
        if channel == "flyai" and source_type != "commercial_inventory":
            report.error(location, "flyai 渠道证据使用 commercial_inventory 来源类型")
        if source_type == "ranking":
            if item.get("user_authorized_source") is not True:
                report.error(location, "榜单来源由用户授权后用于候选发现")
            if channel not in {"meituan", "amap"}:
                report.error(f"{location}.channel", "榜单证据使用 meituan 或 amap 渠道")
            if item.get("claim_type") != "fact" or item.get("usage") != "discovery":
                report.error(location, "榜单仅记录可核验的入选事实并用于 discovery")
            for field_name in ("ranking_name", "ranking_edition", "ranking_city", "ranked_place_name"):
                if not _nonempty(item.get(field_name)):
                    report.error(f"{location}.{field_name}", "榜单发现必须精确记录榜单、版本、城市和地点")
        if source_type == "ugc" and channel == "xiaohongshu":
            if item.get("ugc_status") not in {"corroborated", "single_report", "promotional"}:
                report.error(f"{location}.ugc_status", "小红书证据必须记录 UGC 质量状态")
            if not _nonempty(item.get("trip_period")):
                report.error(f"{location}.trip_period", "小红书证据必须记录旅行时段/季节")
            page_type = item.get("page_type")
            if page_type not in XHS_PAGE_TYPES:
                report.error(f"{location}.page_type", "必须标记 note / collection / search / profile")
            if not isinstance(item.get("body_read"), bool):
                report.error(f"{location}.body_read", "必须用布尔值记录是否已读取正文")
            if item.get("content_nature") not in {"natural_experience", "promotional"}:
                report.error(f"{location}.content_nature", "必须标记 natural_experience 或 promotional")
            if item.get("usage") not in {"discovery", "support"}:
                report.error(f"{location}.usage", "必须标记 discovery 或 support")
            if page_type == "note":
                _parse_date(item.get("published_at"), f"{location}.published_at", report)
                if _nonempty(item.get("url")) and not XHS_NOTE_URL_RE.match(
                    _canonical_url(item["url"])
                ):
                    report.error(f"{location}.url", "单篇笔记必须使用可回读的小红书正文链接")
                if packet.get("schema_version") == "6.2":
                    experience_basis = item.get("experience_basis")
                    if experience_basis not in XHS_EXPERIENCE_BASES:
                        report.error(
                            f"{location}.experience_basis",
                            "必须是 firsthand / pre_trip_list / aggregation / repost / unknown",
                        )
                    if not _nonempty(item.get("independence_group")):
                        report.error(
                            f"{location}.independence_group",
                            "必须为同一次旅行、素材或转载链记录独立组",
                        )

                    comment_status = item.get("comment_status")
                    comment_count = item.get("comment_count")
                    if comment_status not in XHS_COMMENT_STATUSES:
                        report.error(
                            f"{location}.comment_status",
                            "必须是 available_empty / available_nonempty / unavailable",
                        )
                    elif comment_status == "available_empty":
                        if isinstance(comment_count, bool) or comment_count != 0:
                            report.error(
                                f"{location}.comment_count",
                                "available_empty 必须明确记录 0",
                            )
                    elif comment_status == "available_nonempty":
                        if (
                            isinstance(comment_count, bool)
                            or not isinstance(comment_count, int)
                            or comment_count <= 0
                        ):
                            report.error(
                                f"{location}.comment_count",
                                "available_nonempty 必须记录正整数",
                            )
                    elif comment_count is not None:
                        report.error(
                            f"{location}.comment_count",
                            "评论读取不可用时使用 null，不将失败解释为 0 条",
                        )

                    presentation_url = item.get("presentation_url")
                    access_verified_at = item.get("access_verified_at")
                    access_scope = item.get("access_scope")
                    if _nonempty(presentation_url):
                        if not URL_RE.match(str(presentation_url)):
                            report.error(
                                f"{location}.presentation_url",
                                "必须是发布前实际打开的小红书 HTTP(S) 链接",
                            )
                        presentation_note_id = _xhs_note_id_from_url(presentation_url)
                        audit = item.get("read_audit")
                        source_note_id = (
                            str(audit.get("source_note_id") or "").strip()
                            if isinstance(audit, dict)
                            else ""
                        )
                        if not presentation_note_id or presentation_note_id != source_note_id:
                            report.error(
                                f"{location}.presentation_url",
                                "必须与稳定笔记身份指向同一篇原帖",
                            )
                        _parse_datetime(
                            access_verified_at,
                            f"{location}.access_verified_at",
                            report,
                        )
                        if access_scope not in XHS_ACCESS_SCOPES:
                            report.error(
                                f"{location}.access_scope",
                                "必须记录 public / logged_in_browser / logged_in_chrome_profile / provider_session",
                            )
                    elif access_verified_at is not None or access_scope is not None:
                        report.error(
                            f"{location}.presentation_url",
                            "没有可用展示链接时，访问时间与范围同时使用 null",
                        )
            if page_type != "note" and item.get("usage") != "discovery":
                report.error(f"{location}.usage", "收藏板、搜索页和用户主页仅用于发现地点")
            if item.get("ugc_status") == "promotional" or item.get("content_nature") == "promotional":
                if item.get("usage") != "discovery":
                    report.error(f"{location}.usage", "推广内容仅用于发现地点")
            if item.get("usage") == "support" and not (
                _qualifying_xhs_note(item) or _qualifying_xhs_image(item)
            ):
                report.error(location, "支撑规划或图片的 UGC 必须是已读正文的自然体验单篇笔记")
        _validate_xhs_read_audit(
            item,
            location,
            seen_xhs_note_identities,
            context,
            report,
        )
        if source_type == "ugc" and item.get("claim_type") == "fact" and item.get("confidence") == "high" and not rechecks:
            report.error(location, "只有 UGC 支撑的事实不得在无临行复核时标为 high")
    return index


def _validate_travel_inventory(packet: dict[str, Any], report: Report) -> dict[str, dict[str, Any]]:
    """Validate live travel inventory independently from policy/experience evidence."""
    inventory = _require_object(packet.get("travel_inventory"), "travel_inventory", report)
    credential_paths = _credential_field_paths(inventory, "travel_inventory")
    if credential_paths:
        report.error(
            credential_paths[0],
            "工作包仅记录查询与库存结果，凭证字段保存在运行环境",
        )
    if inventory.get("preferred_provider") != "flyai":
        report.error("travel_inventory.preferred_provider", "动态机票、酒店与门票候选使用 flyai 作为默认高优先级库存源")
    provider_rows = _require_list(inventory.get("providers"), "travel_inventory.providers", report)
    providers = _index_unique(provider_rows, "travel_inventory.providers", report)
    flyai = providers.get("flyai")
    if flyai is None:
        report.error("travel_inventory.providers", "必须记录 flyai Provider 探测")
    else:
        if not _nonempty(flyai.get("adapter_version")):
            report.error("travel_inventory.providers[flyai].adapter_version", "记录实际 FlyAI CLI/适配器版本")
        if flyai.get("status") not in {"available", "unavailable"}:
            report.error("travel_inventory.providers[flyai].status", "必须是 available 或 unavailable")
        _parse_datetime(flyai.get("checked_at"), "travel_inventory.providers[flyai].checked_at", report)
        capabilities = _require_list(
            flyai.get("capabilities"), "travel_inventory.providers[flyai].capabilities", report
        )
        if set(capabilities) != INVENTORY_KINDS:
            report.error(
                "travel_inventory.providers[flyai].capabilities",
                "FlyAI 能力清单固定覆盖 flight / hotel / marriott-hotel / poi",
            )
        if flyai.get("status") == "unavailable" and not _nonempty(flyai.get("reason")):
            report.error("travel_inventory.providers[flyai].reason", "不可用时记录原因")

    query_rows = _require_list(inventory.get("queries"), "travel_inventory.queries", report)
    queries = _index_unique(query_rows, "travel_inventory.queries", report)
    results: dict[str, dict[str, Any]] = {}
    query_for_result: dict[str, str] = {}
    for query_id, query in queries.items():
        location = f"travel_inventory.queries[{query_id}]"
        if query.get("provider") != "flyai":
            report.error(f"{location}.provider", "共享默认动态库存查询使用 flyai")
        kind = query.get("kind")
        if kind not in INVENTORY_KINDS:
            report.error(f"{location}.kind", "必须是 flight / hotel / marriott-hotel / poi")
        status = query.get("status")
        if status not in INVENTORY_QUERY_STATUSES:
            report.error(f"{location}.status", "必须是 success / no_results / error / not_run")
        _parse_datetime(query.get("checked_at"), f"{location}.checked_at", report)
        input_data = _require_object(query.get("input"), f"{location}.input", report)
        if not input_data:
            report.error(f"{location}.input", "必须保留不含凭证的查询入参")
        if not _nonempty(query.get("message")):
            report.error(f"{location}.message", "每次查询记录 Provider 返回摘要或可审计原因")
        result_rows = _require_list(query.get("results"), f"{location}.results", report)
        if status == "success" and not result_rows:
            report.error(f"{location}.results", "success 查询至少保存一条结果")
        if status != "success" and result_rows:
            report.error(f"{location}.results", "只有 success 查询携带结果")
        local_results = _index_unique(result_rows, f"{location}.results", report)
        for result_id, result in local_results.items():
            result_location = f"{location}.results[{result_id}]"
            if result_id in results:
                report.error(f"{result_location}.id", "库存结果 ID 必须全局唯一")
                continue
            results[result_id] = result
            query_for_result[result_id] = query_id
            if result.get("provider") != "flyai" or result.get("kind") != kind:
                report.error(result_location, "结果 provider/kind 必须与所属查询一致")
            if not _nonempty(result.get("stable_id")) or not _nonempty(result.get("name")):
                report.error(result_location, "必须保存 stable_id 和商品/地点名称")
            if not _nonempty(result.get("city")):
                report.error(f"{result_location}.city", "必须保存城市")
            if result.get("status") not in INVENTORY_RESULT_STATUSES:
                report.error(f"{result_location}.status", "必须是 bookable / informational / unavailable")
            price = _require_object(result.get("price"), f"{result_location}.price", report)
            for field_name in ("raw", "amount", "currency", "unit"):
                if field_name not in price:
                    report.error(f"{result_location}.price.{field_name}", "价格对象保留固定字段，无值时使用 null")
            if price.get("raw") is not None and not _nonempty(price.get("raw")):
                report.error(f"{result_location}.price.raw", "必须是 Provider 原始价格文本或 null")
            amount = price.get("amount")
            if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount < 0):
                report.error(f"{result_location}.price.amount", "解析金额必须是非负数值或 null")
            if amount is not None and not _nonempty(price.get("raw")):
                report.error(f"{result_location}.price.raw", "解析金额同时保留 Provider 原始价格")
            for field_name in ("currency", "unit"):
                if price.get(field_name) is not None and not _nonempty(price.get(field_name)):
                    report.error(f"{result_location}.price.{field_name}", "必须是非空文本或 null")
            for field_name in ("booking_url", "image_url"):
                value = result.get(field_name)
                if value is not None and (not _nonempty(value) or not URL_RE.match(value)):
                    report.error(f"{result_location}.{field_name}", "必须是 HTTP(S) URL 或 null")
            if result.get("status") == "bookable" and not _nonempty(result.get("booking_url")):
                report.error(f"{result_location}.booking_url", "bookable 结果保存 FlyAI 原始跳转链接")
            if result.get("status") == "unavailable" and result.get("booking_url") is not None:
                report.error(f"{result_location}.booking_url", "unavailable 结果的预订链接使用 null")
            raw_paths = _require_object(
                result.get("raw_field_paths"), f"{result_location}.raw_field_paths", report
            )
            for field_name in ("stable_id", "name", "price", "booking_url", "image_url"):
                if field_name not in raw_paths:
                    report.error(
                        f"{result_location}.raw_field_paths.{field_name}",
                        "使用字段路径记录 Provider 原始返回映射，无原值时用 null",
                    )
                    continue
                path_value = raw_paths.get(field_name)
                path_is_valid = _nonempty(path_value) or (
                    isinstance(path_value, list)
                    and bool(path_value)
                    and all(_nonempty(path) for path in path_value)
                )
                if path_value is not None and not path_is_valid:
                    report.error(
                        f"{result_location}.raw_field_paths.{field_name}",
                        "原始字段路径必须是非空文本、非空文本数组或 null",
                    )
                result_has_value = (
                    price.get("raw") is not None
                    if field_name == "price"
                    else result.get(field_name) is not None
                )
                if result_has_value and path_value is None:
                    report.error(
                        f"{result_location}.raw_field_paths.{field_name}",
                        "结果字段有值时必须记录 Provider 原始字段路径",
                    )
    report.metrics["travel_inventory"] = {
        "provider_status": flyai.get("status") if isinstance(flyai, dict) else None,
        "query_count": len(queries),
        "result_count": len(results),
    }
    return {"queries": queries, "results": results, "query_for_result": query_for_result}


def _validate_image_binding(
    image: dict[str, Any],
    place_id: str,
    place: dict[str, Any],
    cities: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    inventory_results: dict[str, dict[str, Any]],
    location: str,
    context: ValidationContext,
    required_asset_scopes: set[str],
    report: Report,
) -> bool:
    error_count = len(report.errors)
    evidence_id = image.get("evidence_id")
    evidence_item = evidence.get(evidence_id, {})
    if evidence_id not in evidence:
        report.error(f"{location}.evidence_id", "图片证据引用不存在")
    elif evidence_item.get("claim_type") != "image":
        report.error(f"{location}.evidence_id", "必须引用 claim_type=image 的证据")
    if not _nonempty(image.get("source_url")):
        report.error(f"{location}.source_url", "保留原始图片 URL 只用于来源溯源")
    elif not URL_RE.match(image["source_url"]):
        report.error(f"{location}.source_url", "必须是 HTTP(S) 溯源 URL")

    asset_ref = str(image.get("asset_ref") or "").strip()
    asset_path = Path(asset_ref)
    parsed_asset_ref = urlparse(asset_ref)
    if (
        not asset_ref
        or parsed_asset_ref.scheme
        or parsed_asset_ref.netloc
        or asset_path.is_absolute()
        or ".." in asset_path.parts
    ):
        report.error(
            f"{location}.asset_ref",
            "发布图片必须使用工作包目录内的相对本地资产路径",
        )

    asset = _require_object(image.get("asset"), f"{location}.asset", report)
    if not re.fullmatch(r"[0-9a-f]{64}", str(asset.get("sha256") or "")):
        report.error(f"{location}.asset.sha256", "必须是本地图片字节的 64 位小写 SHA-256")
    if asset.get("mime_type") not in MIME_EXTENSIONS:
        report.error(
            f"{location}.asset.mime_type",
            "必须是受支持的 PNG / JPEG / GIF / WebP MIME",
        )
    for field_name in ("bytes", "width", "height"):
        value = asset.get(field_name)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            report.error(f"{location}.asset.{field_name}", "必须是大于 0 的整数")
    if not _nonempty(asset.get("retrieved_at")):
        report.error(f"{location}.asset.retrieved_at", "必须记录素材落地时间")
    else:
        _parse_datetime(asset.get("retrieved_at"), f"{location}.asset.retrieved_at", report)

    rights = _require_object(
        image.get("publication_rights"),
        f"{location}.publication_rights",
        report,
    )
    if rights.get("status") not in ALLOWED_RIGHTS_STATUSES:
        report.error(
            f"{location}.publication_rights.status",
            "必须记录 user_owned / licensed / provider_permitted / user_directed_private_use",
        )
    if not _nonempty(rights.get("basis")):
        report.error(f"{location}.publication_rights.basis", "必须记录发布授权依据")
    if not _nonempty(rights.get("confirmed_at")):
        report.error(f"{location}.publication_rights.confirmed_at", "必须记录授权确认时间")
    else:
        _parse_datetime(
            rights.get("confirmed_at"),
            f"{location}.publication_rights.confirmed_at",
            report,
        )
    raw_scopes = _require_list(
        rights.get("scopes"),
        f"{location}.publication_rights.scopes",
        report,
    )
    scopes = {str(scope) for scope in raw_scopes}
    if not scopes or not scopes.issubset(PUBLISH_SCOPES):
        report.error(
            f"{location}.publication_rights.scopes",
            "只使用 notion / feishu / markdown，且至少包含一个发布范围",
        )
    missing_scopes = required_asset_scopes - scopes
    if missing_scopes:
        report.error(
            f"{location}.publication_rights.scopes",
            "未覆盖本次交付目标: " + "、".join(sorted(missing_scopes)),
        )

    if not context.fixture_mode:
        if context.packet_dir is None:
            report.error(
                f"{location}.asset_ref",
                "交付态图片校验必须提供工作包文件路径",
            )
        elif asset_ref:
            try:
                validate_asset_contract(image, context.packet_dir)
            except ImageAssetError as exc:
                report.error(f"{location}.asset_ref", str(exc))
    if image.get("source_kind") not in IMAGE_SOURCE_KINDS:
        report.error(f"{location}.source_kind", "必须是 official / xiaohongshu_ugc / flyai_inventory")
    if image.get("place_ref") != place_id:
        report.error(f"{location}.place_ref", "图片必须精确回指所属地点")
    place_name = str(place.get("name") or "").strip()
    if str(image.get("matched_place_name") or "").strip() != place_name:
        report.error(f"{location}.matched_place_name", "图片地点名必须与地点库主键精确一致")
    claim = str(evidence_item.get("claim") or "").strip()
    if place_name and place_name not in claim:
        report.error(
            f"{location}.evidence_id",
            "图片来源证据的 claim 必须明确指向地点主键，不仅依赖 matched_place_name 或视觉复核自报",
        )
    expected_city = str(cities.get(place.get("city_id"), {}).get("name") or "").strip()
    if str(image.get("matched_city") or "").strip() != expected_city:
        report.error(f"{location}.matched_city", "图片城市必须与地点记录一致")
    review = _require_object(image.get("visual_review"), f"{location}.visual_review", report)
    if review.get("status") != "accepted":
        report.error(f"{location}.visual_review.status", "逐图视觉复核通过后使用 accepted")
    for field_name in ("reviewed_at", "basis"):
        if not _nonempty(review.get(field_name)):
            report.error(f"{location}.visual_review.{field_name}", "必填")
    if _nonempty(review.get("reviewed_at")):
        _parse_datetime(review.get("reviewed_at"), f"{location}.visual_review.reviewed_at", report)
    generic_context = " ".join(
        str(value or "")
        for value in (
            image.get("caption"),
            review.get("basis"),
            evidence_item.get("claim"),
            evidence_item.get("publisher"),
        )
    )
    if GENERIC_IMAGE_CONTEXT_RE.search(generic_context):
        report.error(
            location,
            "泛路线、地区环境或同区域上下文图不是目标 POI 图片，不计入图片覆盖率",
        )
    source_host = _url_host(image.get("source_url"))
    evidence_host = _url_host(evidence_item.get("url"))
    if image.get("source_kind") == "xiaohongshu_ugc":
        if not (
            evidence_item.get("source_type") == "ugc"
            and evidence_item.get("channel") == "xiaohongshu"
            and evidence_item.get("page_type") == "note"
            and evidence_item.get("body_read") is True
        ):
            report.error(f"{location}.evidence_id", "小红书图片使用已逐篇回读的 UGC 原帖 image 证据")
        image_index = image.get("source_image_index")
        if isinstance(image_index, bool) or not isinstance(image_index, int) or image_index < 0:
            report.error(f"{location}.source_image_index", "小红书原帖使用从 0 开始的逐图索引")
        if not _nonempty(image.get("source_image_id")):
            report.error(f"{location}.source_image_id", "小红书图片保存 image_list.file_id 稳定身份")
        if source_host and not XHS_IMAGE_HOST_RE.search(source_host):
            report.error(f"{location}.source_url", "小红书 UGC 图片的 source_url 必须来自小红书图片域名")
        audit = evidence_item.get("read_audit", {})
        field_paths = audit.get("field_paths", {}) if isinstance(audit, dict) else {}
        if not _nonempty(field_paths.get("images")):
            report.error(f"evidence[{evidence_id}].read_audit.field_paths.images", "图片证据必须记录 image_list 字段路径")
        snapshot_ref = str(audit.get("raw_snapshot_ref") or "") if isinstance(audit, dict) else ""
        snapshot_path = _snapshot_path(snapshot_ref, context)
        source_image_id = str(image.get("source_image_id") or "").strip()
        if snapshot_path and snapshot_path.is_file() and source_image_id:
            if snapshot_path.suffix.casefold() not in {".json", ".md", ".html"}:
                report.error(
                    f"{location}.source_image_id",
                    "小红书发布图片使用可检索的 json/md/html 原帖快照核验 file_id",
                )
            else:
                try:
                    snapshot_text = snapshot_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    snapshot_text = ""
                if source_image_id not in snapshot_text:
                    report.error(
                        f"{location}.source_image_id",
                        "必须在该原帖 raw_snapshot_ref 中找到同一 file_id，才能证明图片来自该帖",
                    )
    elif image.get("source_kind") == "official":
        if not (
            evidence_item.get("source_type") == "official"
            and evidence_item.get("channel") in {"website", "wechat"}
        ):
            report.error(f"{location}.evidence_id", "官方图片使用 official + website/wechat 的 image 证据")
        if (
            XHS_IMAGE_HOST_RE.search(source_host)
            or COMMERCIAL_IMAGE_HOST_RE.search(source_host)
            or XHS_IMAGE_HOST_RE.search(evidence_host)
            or COMMERCIAL_IMAGE_HOST_RE.search(evidence_host)
        ):
            report.error(
                f"{location}.source_kind",
                "小红书或商业库存 CDN 不能改标为 official 图源",
            )
        if image.get("inventory_result_ref") is not None:
            report.error(f"{location}.inventory_result_ref", "官方图片的 inventory_result_ref 使用 null")
    elif image.get("source_kind") == "flyai_inventory":
        if not (
            evidence_item.get("source_type") == "commercial_inventory"
            and evidence_item.get("channel") == "flyai"
        ):
            report.error(f"{location}.evidence_id", "FlyAI 图片使用 commercial_inventory/flyai 的 image 证据")
        inventory_ref = image.get("inventory_result_ref")
        result = inventory_results.get(inventory_ref)
        if result is None:
            report.error(f"{location}.inventory_result_ref", "必须引用已审计的 FlyAI 结果")
        else:
            if result.get("kind") not in {"hotel", "marriott-hotel", "poi"}:
                report.error(f"{location}.inventory_result_ref", "地点图片只引用 hotel / marriott-hotel / poi 结果")
            if result.get("name") != place.get("name") or result.get("city") != expected_city:
                report.error(f"{location}.inventory_result_ref", "FlyAI 结果的 name/city 必须与地点精确匹配")
            if image.get("source_url") != result.get("image_url"):
                report.error(f"{location}.source_url", "必须使用该 FlyAI 结果返回的图片 URL")
            if evidence_item.get("url") != image.get("source_url"):
                report.error(f"{location}.evidence_id", "FlyAI 图片证据 URL 必须与库存图片 URL 逐字一致")
    elif image.get("inventory_result_ref") is not None:
        report.error(f"{location}.inventory_result_ref", "仅 FlyAI 库存图片填写 inventory_result_ref")
    return len(report.errors) == error_count


def _shared_space_duplicate_allowed(
    entries: list[dict[str, Any]],
    places: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    report: Report,
) -> bool:
    place_ids = {str(entry["place_id"]) for entry in entries}
    shared_refs = {
        str(entry["image"].get("shared_space_evidence_id") or "").strip()
        for entry in entries
    }
    if shared_refs == {""}:
        return False
    location = str(entries[0]["location"])
    if "" in shared_refs or len(shared_refs) != 1:
        report.error(
            f"{location}.shared_space_evidence_id",
            "共用图片的所有地点必须引用同一条同空间证据",
        )
        return False
    categories = {str(places.get(place_id, {}).get("category") or "") for place_id in place_ids}
    if len(place_ids) != 2 or categories != {"住宿", "美食"}:
        report.error(
            f"{location}.shared_space_evidence_id",
            "共图例外仅适用于一家酒店与其内部餐厅",
        )
        return False
    evidence_id = next(iter(shared_refs))
    item = evidence.get(evidence_id)
    if not isinstance(item, dict):
        report.error(f"{location}.shared_space_evidence_id", "同空间证据引用不存在")
        return False
    relation = item.get("shared_space")
    if not isinstance(relation, dict):
        report.error(f"evidence[{evidence_id}].shared_space", "必须使用结构化同空间证据")
        return False
    relation_refs = relation.get("place_refs")
    valid = True
    if item.get("claim_type") != "fact" or item.get("source_type") != "official":
        report.error(f"evidence[{evidence_id}]", "酒店与内部餐厅共图使用 official/fact 同空间证据")
        valid = False
    if relation.get("relationship") != "hotel_internal_venue":
        report.error(f"evidence[{evidence_id}].shared_space.relationship", "必须是 hotel_internal_venue")
        valid = False
    if relation.get("image_depicts") != "shared_physical_space":
        report.error(f"evidence[{evidence_id}].shared_space.image_depicts", "必须明确图片主体是 shared_physical_space")
        valid = False
    if not isinstance(relation_refs, list) or set(relation_refs) != place_ids or len(relation_refs) != 2:
        report.error(f"evidence[{evidence_id}].shared_space.place_refs", "必须精确包含该酒店和内部餐厅")
        valid = False
    claim = str(item.get("claim") or "")
    for place_id in place_ids:
        name = str(places.get(place_id, {}).get("name") or "")
        if name and name not in claim:
            report.error(f"evidence[{evidence_id}].claim", "同空间声明必须明确写出酒店和内部餐厅名称")
            valid = False
            break
    return valid


def _validate_places(
    packet: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    cities: dict[str, dict[str, Any]],
    inventory_results: dict[str, dict[str, Any]],
    context: ValidationContext,
    report: Report,
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    database = _require_object(packet.get("places_database"), "places_database", report)
    policy = _require_object(database.get("field_policy"), "places_database.field_policy", report)
    rows = _require_list(database.get("records"), "places_database.records", report)
    index = _index_unique(rows, "places_database.records", report)
    names: set[str] = set()
    all_tags: set[str] = set()
    any_reservation = False
    image_entries: list[dict[str, Any]] = []
    target_scope_map = {
        "notion": "notion",
        "feishu": "feishu",
        "local_markdown": "markdown",
    }
    output_targets = packet.get("profile", {}).get("output_policy", {}).get("targets", [])
    required_asset_scopes = {
        target_scope_map[target]
        for target in output_targets
        if target in target_scope_map
    }
    tag_option_limit = policy.get("tag_option_limit", 100)
    if (
        not isinstance(tag_option_limit, int)
        or isinstance(tag_option_limit, bool)
        or tag_option_limit < 1
        or tag_option_limit > 100
    ):
        report.error(
            "places_database.field_policy.tag_option_limit",
            "必须是 1–100 的整数",
        )
        tag_option_limit = 100
    synonym_policy = policy.get("tag_synonyms", {})
    if not isinstance(synonym_policy, dict):
        report.error("places_database.field_policy.tag_synonyms", "必须是 canonical -> aliases object")
        synonym_policy = {}
    tag_aliases: dict[str, str] = {}
    for canonical, aliases_value in synonym_policy.items():
        if not _nonempty(canonical):
            report.error("places_database.field_policy.tag_synonyms", "规范标签必须是非空字符串")
            continue
        aliases = _require_list(
            aliases_value,
            f"places_database.field_policy.tag_synonyms.{canonical}",
            report,
        )
        for position, alias in enumerate(aliases):
            if not _nonempty(alias) or alias == canonical:
                report.error(
                    f"places_database.field_policy.tag_synonyms.{canonical}[{position}]",
                    "同义词必须是不同于规范标签的非空字符串",
                )
                continue
            if alias in tag_aliases and tag_aliases[alias] != canonical:
                report.error(
                    f"places_database.field_policy.tag_synonyms.{canonical}[{position}]",
                    f"同义词已映射到 {tag_aliases[alias]}",
                )
            tag_aliases[str(alias)] = str(canonical)
    for identifier, item in index.items():
        location = f"places_database.records[{identifier}]"
        for field_name in ("name", "category"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        city_id = item.get("city_id")
        if not _nonempty(city_id):
            report.error(
                f"{location}.city_id",
                "每条地点记录使用稳定 city_id 关联所属城市",
            )
        elif city_id not in cities:
            report.error(
                f"{location}.city_id",
                "city_id 必须引用 cities 中的稳定城市 ID",
            )
        role = _planning_role(packet, identifier, item)
        if packet.get("schema_version") == "6.2":
            if item.get("planning_role") not in PLANNING_ROLES:
                report.error(
                    f"{location}.planning_role",
                    "必须是 scheduled / fallback / recommended",
                )
            if not _nonempty(item.get("suitability_note")):
                report.error(f"{location}.suitability_note", "必须说明适用情境")
            if "selected" in item:
                if not isinstance(item.get("selected"), bool):
                    report.error(f"{location}.selected", "兼容字段 selected 必须是布尔值")
                elif item.get("selected") is not (role in STRICT_RESEARCH_ROLES):
                    report.error(
                        f"{location}.selected",
                        "兼容字段需与 planning_role 一致：scheduled/fallback=true，recommended=false",
                    )
        elif not isinstance(item.get("selected"), bool):
            report.error(f"{location}.selected", "必须用布尔值标记是否进入行程")
        if (
            packet.get("schema_version") == "6.2"
            or item.get("selected") is True
        ) and item.get("research_tier") not in RESEARCH_TIERS:
            report.error(f"{location}.research_tier", "公开地点必须标记 core / standard / transport_only")
        if (
            item.get("research_tier") == "transport_only"
            and item.get("category") not in PURE_TRANSPORT_CATEGORIES
        ):
            report.error(f"{location}.research_tier", "transport_only 仅用于纯交通节点")
        name = str(item.get("name") or "").strip()
        if name in names:
            report.error(f"{location}.name", "地点主键名称重复")
        names.add(name)
        tags = _require_list(item.get("tags"), f"{location}.tags", report)
        if not tags or not all(_nonempty(tag) for tag in tags):
            report.error(f"{location}.tags", "必须至少有一个有效标签")
        normalized_tags = [str(tag).strip() for tag in tags if _nonempty(tag)]
        if len(normalized_tags) != len(set(normalized_tags)):
            report.error(f"{location}.tags", "同一地点的标签不得重复")
        all_tags.update(normalized_tags)
        for position, tag in enumerate(normalized_tags):
            if tag in tag_aliases:
                report.error(
                    f"{location}.tags[{position}]",
                    f"使用规范标签“{tag_aliases[tag]}”",
                )
        if policy.get("region_enabled") and not _nonempty(item.get("region")):
            report.error(f"{location}.region", "已启用地区字段时每条地点都必填")
        if not policy.get("region_enabled") and "region" in item:
            report.error(f"{location}.region", "单一地区关闭字段时应省略该属性")
        if "parking_advice" not in item:
            report.error(f"{location}.parking_advice", "字段必须存在，可为空")
        if "images" not in item:
            report.error(f"{location}.images", "字段必须存在，可为空数组")
        reservation = item.get("reservation")
        if isinstance(reservation, dict) and reservation.get("required") is True:
            any_reservation = True
            if not _nonempty(reservation.get("instruction")):
                report.error(f"{location}.reservation.instruction", "需预约时必须说明方式")
            _refs(reservation.get("evidence_ids"), evidence, f"{location}.reservation.evidence_ids", report)
        _refs(item.get("evidence_ids"), evidence, f"{location}.evidence_ids", report)
        for position, image in enumerate(_require_list(item.get("images"), f"{location}.images", report)):
            image = _require_object(image, f"{location}.images[{position}]", report)
            image_location = f"{location}.images[{position}]"
            valid = _validate_image_binding(
                image,
                identifier,
                item,
                cities,
                evidence,
                inventory_results,
                image_location,
                context,
                required_asset_scopes,
                report,
            )
            image_entries.append(
                {
                    "place_id": identifier,
                    "image": image,
                    "location": image_location,
                    "identity": _image_identity(image),
                    "valid": valid,
                }
            )
    if any_reservation and policy.get("reservation_enabled") is not True:
        report.error("places_database.field_policy.reservation_enabled", "任一地点需预约时必须启用")
    if not any_reservation and policy.get("reservation_enabled") is True:
        report.error("places_database.field_policy.reservation_enabled", "全部无需预约时应省略该字段")
    if len(all_tags) > tag_option_limit:
        report.error(
            "places_database.records.tags",
            f"标签选项数 {len(all_tags)} 超过上限 {tag_option_limit}，需先合并同义词",
        )
    published_city_ids = {
        str(item.get("city_id"))
        for item in index.values()
        if _nonempty(item.get("city_id"))
    }
    if len(published_city_ids) > 1 and policy.get("region_enabled") is not True:
        report.error("places_database.field_policy.region_enabled", "公开地点涵盖多城市时必须启用地区字段")
    entries_by_identity: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in image_entries:
        identity = entry["identity"]
        if identity is not None:
            entries_by_identity.setdefault(identity, []).append(entry)
    for entries in entries_by_identity.values():
        place_ids = {entry["place_id"] for entry in entries}
        if len(place_ids) <= 1:
            continue
        if _shared_space_duplicate_allowed(entries, index, evidence, report):
            continue
        report.error(
            str(entries[0]["location"]),
            "同一图片默认不得跨不同地点复用；当前关联: " + ", ".join(sorted(place_ids)),
        )
        for entry in entries:
            entry["valid"] = False
    authentic_image_place_ids = {
        str(entry["place_id"])
        for entry in image_entries
        if entry["valid"] is True
    }
    return index, authentic_image_place_ids


def _validate_cities(packet: dict[str, Any], report: Report) -> dict[str, dict[str, Any]]:
    rows = _require_list(packet.get("cities"), "cities", report)
    index = _index_unique(rows, "cities", report)
    for identifier, item in index.items():
        location = f"cities[{identifier}]"
        for field_name in ("name", "country", "weather_city_name"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        if item.get("country") == "中国":
            code = str(item.get("weather_code") or "")
            if not re.fullmatch(r"\d{9}", code):
                report.error(f"{location}.weather_code", "中国城市必须使用 9 位城市级代码")
            elif _nonempty(item.get("weather_city_name")):
                try:
                    resolved = resolve_city(
                        str(item["weather_city_name"]),
                        str(item.get("province") or "") or None,
                    )
                except WeatherLookupError as exc:
                    report.error(f"{location}.weather_city_name", f"城市代码库无法解析: {exc}")
                else:
                    if resolved.get("code") != code:
                        report.error(
                            f"{location}.weather_code",
                            f"与城市代码库不一致：{resolved.get('display_name')} 应为 {resolved.get('code')}",
                        )
    return index


def _validate_alternative(
    packet: dict[str, Any],
    alternative: Any,
    location: str,
    places: dict[str, dict[str, Any]],
    expected_category: str,
    report: Report,
) -> None:
    if alternative is None:
        return
    alt = _require_object(alternative, location, report)
    for field_name in ("place_ref", "trigger", "reason"):
        if not _nonempty(alt.get(field_name)):
            report.error(f"{location}.{field_name}", "备选必须同时包含地点、触发条件和原因")
    ref = alt.get("place_ref")
    if ref and ref not in places:
        report.error(f"{location}.place_ref", "引用的备选地点不存在")
    elif ref and places[ref].get("category") not in (FOOD if expected_category == "美食" else {expected_category}):
        report.error(f"{location}.place_ref", f"备选地点分类必须是{expected_category}")
    elif ref and _planning_role(packet, str(ref), places[ref]) not in {"scheduled", "fallback"}:
        report.error(f"{location}.place_ref", "具体备选地点必须标记 planning_role=fallback")


def _validate_weather(
    day: dict[str, Any],
    day_location: str,
    cities: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    used_weather_evidence_ids: set[str],
    report: Report,
) -> None:
    sidebar = _require_object(day.get("sidebar"), f"{day_location}.sidebar", report)
    expected_keys = {"weather", "lodging", "meals"}
    if set(sidebar.keys()) != expected_keys:
        report.error(f"{day_location}.sidebar", "字段集合必须且仅能是 weather、lodging、meals；渲染顺序固定为天气 → 入住 → 就餐")
    weather = _require_object(sidebar.get("weather"), f"{day_location}.sidebar.weather", report)
    status = weather.get("status")
    if status not in WEATHER_STATUSES:
        report.error(f"{day_location}.sidebar.weather.status", "枚举值无效")
        return
    sequence = _require_list(day.get("city_sequence"), f"{day_location}.city_sequence", report)
    if not sequence:
        report.error(f"{day_location}.city_sequence", "至少包含一个城市")
    if len(sequence) != len(dict.fromkeys(sequence)):
        report.error(f"{day_location}.city_sequence", "城市序列必须去重且保留首次顺序")
    _refs(sequence, cities, f"{day_location}.city_sequence", report)
    observations = _require_list(weather.get("observations", []), f"{day_location}.sidebar.weather.observations", report)
    if status != "available":
        if observations:
            report.error(f"{day_location}.sidebar.weather.observations", "非 available 状态不得保留会被误展示的天气值")
        if status == "omitted_no_date" and day.get("date") is not None:
            report.error(f"{day_location}.sidebar.weather.status", "日期已明确时不能使用 omitted_no_date")
        if day.get("date") is not None and weather.get("queried_on") is not None:
            queried = _parse_date(weather.get("queried_on"), f"{day_location}.sidebar.weather.queried_on", report)
            forecast = _parse_date(weather.get("forecast_for") or day.get("date"), f"{day_location}.sidebar.weather.forecast_for", report)
            if queried and forecast:
                delta = (forecast - queried).days
                expected = "omitted_past_date" if delta < 0 else "omitted_out_of_range" if delta > 39 else None
                if expected and status != expected:
                    report.error(f"{day_location}.sidebar.weather.status", f"按 D0–D39 边界应为 {expected}")
                if expected is None and status in {"omitted_past_date", "omitted_out_of_range"}:
                    report.error(f"{day_location}.sidebar.weather.status", "D0–D39 内不得使用超范围或过去日期状态")
        return

    queried = _parse_date(weather.get("queried_on"), f"{day_location}.sidebar.weather.queried_on", report)
    forecast = _parse_date(weather.get("forecast_for"), f"{day_location}.sidebar.weather.forecast_for", report)
    day_date = _parse_date(day.get("date"), f"{day_location}.date", report) if day.get("date") else None
    if queried and forecast:
        delta = (forecast - queried).days
        if delta < 0 or delta > 39:
            report.error(f"{day_location}.sidebar.weather.status", "available 只能用于 D0–D39")
    if day_date and forecast and day_date != forecast:
        report.error(f"{day_location}.sidebar.weather.forecast_for", "必须与行程日期一致")
    observed: dict[str, dict[str, Any]] = {}
    if not observations:
        report.error(
            f"{day_location}.sidebar.weather.observations",
            "available 至少包含一个已查到的城市天气；全部未查到时使用 unavailable",
        )
    for position, raw in enumerate(observations):
        item = _require_object(raw, f"{day_location}.sidebar.weather.observations[{position}]", report)
        city_id = item.get("city_id")
        if city_id in observed:
            report.error(f"{day_location}.sidebar.weather.observations[{position}].city_id", "城市天气重复")
        observed[city_id] = item
        city = cities.get(city_id)
        if not city:
            report.error(f"{day_location}.sidebar.weather.observations[{position}].city_id", "城市引用不存在")
            continue
        low, high = item.get("low_c"), item.get("high_c")
        if not isinstance(low, (int, float)) or isinstance(low, bool) or not isinstance(high, (int, float)) or isinstance(high, bool):
            report.error(f"{day_location}.sidebar.weather.observations[{position}]", "温度必须是数值")
        elif low > high:
            report.error(f"{day_location}.sidebar.weather.observations[{position}]", "最低温不得高于最高温")
        condition = item.get("condition")
        emoji = item.get("emoji") or ""
        expected_emoji = weather_emoji(condition)
        if emoji != expected_emoji:
            report.error(f"{day_location}.sidebar.weather.observations[{position}].emoji", f"必须按固定映射为 {expected_emoji or '空'}")
        if city.get("country") == "中国":
            expected_url = f"https://www.weather.com.cn/weather40d/{city.get('weather_code')}.shtml"
            if item.get("source_url") != expected_url:
                report.error(f"{day_location}.sidebar.weather.observations[{position}].source_url", "城市代码与中国天气网 URL 不一致")
        evidence_id = item.get("evidence_id")
        evidence_location = f"{day_location}.sidebar.weather.observations[{position}].evidence_id"
        if not _nonempty(evidence_id):
            report.error(evidence_location, "available 天气观测必须引用独立事实证据")
        elif evidence_id not in evidence:
            report.error(f"{day_location}.sidebar.weather.observations[{position}].evidence_id", "证据引用不存在")
        else:
            if evidence_id in used_weather_evidence_ids:
                report.error(evidence_location, "每个城市、每个日期的天气 observation 使用独立证据")
            used_weather_evidence_ids.add(evidence_id)
            weather_evidence = evidence[evidence_id]
            if not (
                weather_evidence.get("claim_type") == "fact"
                and weather_evidence.get("source_type") == "official"
                and weather_evidence.get("channel") == "website"
            ):
                report.error(evidence_location, "天气观测必须引用 official/website 的 fact 证据")
            if _canonical_url(weather_evidence.get("url")) != _canonical_url(item.get("source_url")):
                report.error(evidence_location, "天气证据 URL 必须与该观测 source_url 一致")
            claim = str(weather_evidence.get("claim") or "")
            forecast_text = str(weather.get("forecast_for") or "")
            if forecast_text and forecast_text not in claim:
                report.error(evidence_location, f"天气证据 claim 必须明确包含观测日期 {forecast_text}")
            city_names = {
                str(city.get("name") or "").strip(),
                str(city.get("weather_city_name") or "").strip(),
            } - {""}
            if city_names and not any(city_name in claim for city_name in city_names):
                report.error(evidence_location, "天气证据 claim 必须明确包含该观测城市")
            for temperature in (low, high):
                if isinstance(temperature, (int, float)) and not isinstance(temperature, bool):
                    rendered_temperature = (
                        str(int(temperature)) if float(temperature).is_integer() else str(temperature)
                    )
                    if f"{rendered_temperature}℃" not in claim:
                        report.error(
                            evidence_location,
                            f"天气证据 claim 必须明确包含观测温度 {rendered_temperature}℃",
                        )
            normalized_condition = str(condition or "").strip()
            if normalized_condition and normalized_condition not in claim:
                report.error(
                    evidence_location,
                    f"天气证据 claim 必须明确包含该观测天气状态 {normalized_condition}",
                )
            if weather_evidence.get("checked_at") != weather.get("queried_on"):
                report.error(evidence_location, "天气证据 checked_at 必须与 queried_on 一致")
    extra_city_ids = set(observed) - set(sequence)
    if extra_city_ids:
        report.error(
            f"{day_location}.sidebar.weather.observations",
            "available 只记录当日途经城市；未查到的城市保留城市名即可",
        )


def _validate_days(
    packet: dict[str, Any],
    places: dict[str, dict[str, Any]],
    cities: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    report: Report,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    rows = _require_list(packet.get("days"), "days", report)
    days = _index_unique(rows, "days", report)
    events: dict[str, dict[str, Any]] = {}
    used_weather_evidence_ids: set[str] = set()
    trip = _require_object(packet.get("trip"), "trip", report)
    start_at = _parse_datetime(trip.get("start_at"), "trip.start_at", report, nullable=True)
    _parse_datetime(trip.get("end_at"), "trip.end_at", report, nullable=True)
    for day_id, day in days.items():
        location = f"days[{day_id}]"
        if day.get("date") is not None:
            _parse_date(day.get("date"), f"{location}.date", report)
        timeline = _require_list(day.get("timeline"), f"{location}.timeline", report)
        if not timeline:
            report.error(f"{location}.timeline", "每日至少有一个事件")
        local_events = _index_unique(timeline, f"{location}.timeline", report)
        sorted_events = sorted(
            local_events.items(),
            key=lambda pair: (pair[1].get("sort_order", 10**9), pair[0]),
        )
        for event_id, event in sorted_events:
            if event_id in events:
                report.error(f"{location}.timeline[{event_id}].id", "事件 ID 必须全局唯一")
            events[event_id] = event
            event_location = f"{location}.timeline[{event_id}]"
            kind = event.get("kind")
            required = ("start_time", "destination", "activity")
            if kind == "transit":
                required = ("start_time", "origin", "transport_mode", "arrival_time", "destination", "activity")
            elif kind != "onsite":
                report.error(f"{event_location}.kind", "只能是 transit 或 onsite")
            for field_name in required:
                if not _nonempty(event.get(field_name)):
                    report.error(f"{event_location}.{field_name}", "必填")
            start_minutes = _parse_time(event.get("start_time"), f"{event_location}.start_time", report)
            if kind == "transit":
                arrival_minutes = _parse_time(event.get("arrival_time"), f"{event_location}.arrival_time", report)
                offset = event.get("arrival_day_offset", 0)
                if offset not in {0, 1}:
                    report.error(f"{event_location}.arrival_day_offset", "只能是 0 或 1")
                if start_minutes is not None and arrival_minutes is not None and offset == 0 and arrival_minutes < start_minutes:
                    report.error(event_location, "到达时间早于出发时间，跨夜时必须设 arrival_day_offset=1")
            note = str(event.get("note") or "")
            if TIMELINE_FORBIDDEN.search(note):
                report.error(f"{event_location}.note", "左栏备注只能写执行事项，不得写理由或备选")
            place_ref = event.get("place_ref")
            if place_ref:
                if place_ref not in places:
                    report.error(f"{event_location}.place_ref", "引用的地点不存在")
                elif _planning_role(packet, str(place_ref), places[place_ref]) != "scheduled":
                    report.error(f"{event_location}.place_ref", "排程地点必须标记 planning_role=scheduled")
                elif "selected" in places[place_ref] and places[place_ref].get("selected") is not True:
                    report.error(f"{event_location}.place_ref", "兼容字段需标记 selected=true")
            elif kind == "onsite":
                report.error(f"{event_location}.place_ref", "原地具体活动必须回指地点库")

        _validate_weather(
            day,
            location,
            cities,
            evidence,
            used_weather_evidence_ids,
            report,
        )
        sidebar = day.get("sidebar", {}) if isinstance(day.get("sidebar"), dict) else {}
        lodging = _require_object(sidebar.get("lodging"), f"{location}.sidebar.lodging", report)
        lodging_status = lodging.get("status")
        if lodging_status in {"home", "host", "car", "overnight_transit"}:
            if not _nonempty(lodging.get("label")):
                report.error(f"{location}.sidebar.lodging.label", "写清在哪儿过夜")
        elif lodging_status not in {"hotel", "not_required"}:
            report.error(f"{location}.sidebar.lodging.status", "住宿方式无效")
        if lodging_status == "hotel":
            ref = lodging.get("place_ref")
            if ref not in places or places.get(ref, {}).get("category") != "住宿":
                report.error(f"{location}.sidebar.lodging.place_ref", "必须引用分类为住宿的地点")
            elif _planning_role(packet, str(ref), places[ref]) != "scheduled":
                report.error(f"{location}.sidebar.lodging.place_ref", "入住地点必须标记 planning_role=scheduled")
            elif "selected" in places[ref] and places[ref].get("selected") is not True:
                report.error(f"{location}.sidebar.lodging.place_ref", "入住地点必须标记 selected=true")
        _validate_alternative(packet, lodging.get("alternative"), f"{location}.sidebar.lodging.alternative", places, "住宿", report)

        meals = _require_list(sidebar.get("meals"), f"{location}.sidebar.meals", report)
        if isinstance(sidebar.get("meals"), list) and isinstance(day.get("timeline"), list) and all(isinstance(m, dict) for m in meals):
            meals = resolved_meals(day, places, report)
        seen_meals: set[str] = set()
        timeline_by_place: dict[str, list[dict[str, Any]]] = {}
        for event in timeline:
            if isinstance(event, dict) and event.get("place_ref"):
                timeline_by_place.setdefault(event["place_ref"], []).append(event)
        for position, raw in enumerate(meals):
            meal = _require_object(raw, f"{location}.sidebar.meals[{position}]", report)
            meal_type = meal.get("meal_type")
            if meal_type not in MEAL_TYPES:
                report.error(f"{location}.sidebar.meals[{position}].meal_type", "餐次枚举值无效")
            if meal_type in seen_meals:
                report.error(f"{location}.sidebar.meals[{position}].meal_type", "同一日同一餐次不得重复")
            seen_meals.add(meal_type)
            ref = meal.get("place_ref")
            if not ref and meal.get("source") in {"packed", "hosted", "onboard"}:
                if not _nonempty(meal.get("label")):
                    report.error(f"{location}.sidebar.meals[{position}].label", "写清吃什么或在哪儿吃")
            elif ref not in places or places.get(ref, {}).get("category") not in FOOD:
                report.error(f"{location}.sidebar.meals[{position}].place_ref", "必须引用分类为美食的具体店名")
            elif _planning_role(packet, str(ref), places[ref]) != "scheduled":
                report.error(f"{location}.sidebar.meals[{position}].place_ref", "就餐地点必须标记 planning_role=scheduled")
            elif "selected" in places[ref] and places[ref].get("selected") is not True:
                report.error(f"{location}.sidebar.meals[{position}].place_ref", "就餐地点必须标记 selected=true")
            elif ref not in timeline_by_place:
                report.error(f"{location}.sidebar.meals[{position}].place_ref", "就餐店应同时出现在当日时间线")
            _validate_alternative(packet, meal.get("alternative"), f"{location}.sidebar.meals[{position}].alternative", places, "美食", report)
            if start_at and day.get("date") == start_at.date().isoformat() and ref in timeline_by_place:
                for event in timeline_by_place[ref]:
                    event_minutes = _parse_time(event.get("start_time"), f"{location}.timeline[{event.get('id')}].start_time", Report())
                    trip_minutes = start_at.hour * 60 + start_at.minute
                    if event_minutes is not None and event_minutes < trip_minutes:
                        report.error(f"{location}.sidebar.meals[{position}]", "不得规划行程开始前已结束的餐次")
    return days, events


def _validate_decisions(
    packet: dict[str, Any],
    days: dict[str, dict[str, Any]],
    events: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    cities: dict[str, dict[str, Any]],
    report: Report,
) -> dict[str, dict[str, Any]]:
    rows = _require_list(packet.get("decisions"), "decisions", report)
    decisions = _index_unique(rows, "decisions", report)
    tips = _require_object(packet.get("tips"), "tips", report)
    contingencies = _index_unique(_require_list(tips.get("contingencies"), "tips.contingencies", report), "tips.contingencies", report)
    for identifier, item in decisions.items():
        location = f"decisions[{identifier}]"
        for field_name in ("decision", "objective", "reason", "tradeoff", "confidence"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        if item.get("confidence") not in {"high", "medium", "low"}:
            report.error(f"{location}.confidence", "枚举值无效")
        if not isinstance(item.get("experience_based"), bool):
            report.error(f"{location}.experience_based", "必须用布尔值标记是否为体验型决策")
        place_ids = _require_list(item.get("place_ids"), f"{location}.place_ids", report)
        _refs(place_ids, places, f"{location}.place_ids", report)
        if item.get("experience_based") is True and not place_ids:
            report.error(f"{location}.place_ids", "体验型决策必须记录关联地点")
        constraints = _require_list(item.get("constraints"), f"{location}.constraints", report)
        if not constraints:
            report.error(f"{location}.constraints", "至少记录一项约束")
        alternatives = _require_list(item.get("alternatives"), f"{location}.alternatives", report)
        if item.get("user_fixed") is not True and len(alternatives) < 2 and not _nonempty(item.get("single_option_reason")):
            report.error(f"{location}.alternatives", "非用户固定决策通常至少比较两个候选，否则记录 single_option_reason")
        place_names = {
            str(place.get("name") or "").strip(): place_id
            for place_id, place in places.items()
            if _nonempty(place.get("name"))
        }
        for position, raw_alternative in enumerate(alternatives):
            alt_location = f"{location}.alternatives[{position}]"
            alternative = _require_object(raw_alternative, alt_location, report)
            kind = alternative.get("kind")
            if packet.get("schema_version") == "6.2" and kind not in {"place", "strategy"}:
                report.error(f"{alt_location}.kind", "必须是 place 或 strategy")
            ref = alternative.get("place_ref")
            option = str(alternative.get("option") or "").strip()
            if ref is not None:
                if ref not in places:
                    report.error(f"{alt_location}.place_ref", "具体备选地点必须引用地点收集中的真实 POI")
                else:
                    role = _planning_role(packet, str(ref), places[ref])
                    if role not in {"scheduled", "fallback"}:
                        report.error(f"{alt_location}.place_ref", "未排入正文的具体备选必须标记 planning_role=fallback")
                    if ref not in place_ids:
                        report.error(f"{alt_location}.place_ref", "具体备选地点同时列入 decision.place_ids")
            elif kind == "place" or option in place_names:
                if packet.get("schema_version") in {"6.0", "6.1"} and kind is None:
                    matches = [key for key, row in places.items() if row.get("name") == option]
                    if len(matches) == 1 and (matches[0] in place_ids or
                            _planning_role(packet, matches[0], places[matches[0]]) == "scheduled"):
                        continue
                report.error(f"{alt_location}.place_ref", "具体 POI 候选必须使用 place_ref 回指地点收集")
        _refs(item.get("evidence_ids"), evidence, f"{location}.evidence_ids", report)
        if item.get("day_id") is not None and item.get("day_id") not in days:
            report.error(f"{location}.day_id", "日期引用不存在")
        _refs(item.get("event_ids"), events, f"{location}.event_ids", report)
        if str(item.get("reason") or "").strip() in {"很好", "评分高", "很方便", "方便"}:
            report.error(f"{location}.reason", "理由必须有比较性，不能只写空泛判断")
        contingency_id = item.get("contingency_id")
        if item.get("requires_contingency") is True:
            if not contingency_id or contingency_id not in contingencies:
                report.error(f"{location}.contingency_id", "需要预案时必须引用有效 Tips 预案")
    for identifier, item in contingencies.items():
        location = f"tips.contingencies[{identifier}]"
        for field_name in ("trigger", "action", "reason"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        if item.get("day_id") is not None and item.get("day_id") not in days:
            report.error(f"{location}.day_id", "日期引用不存在")
        trigger = str(item.get("trigger") or "")
        trigger_weather_terms = _specific_weather_terms(trigger)
        raw_weather_evidence_ids = _require_list(
            item.get("weather_evidence_ids", []),
            f"{location}.weather_evidence_ids",
            report,
        )
        weather_evidence_ids: list[str] = []
        for position, evidence_id in enumerate(raw_weather_evidence_ids):
            if not _nonempty(evidence_id):
                report.error(
                    f"{location}.weather_evidence_ids[{position}]",
                    "天气证据引用必须是非空字符串",
                )
                continue
            weather_evidence_ids.append(evidence_id)
        if len(weather_evidence_ids) != len(set(weather_evidence_ids)):
            report.error(f"{location}.weather_evidence_ids", "天气证据引用不得重复")
        _refs(weather_evidence_ids, evidence, f"{location}.weather_evidence_ids", report)
        if trigger_weather_terms and not weather_evidence_ids:
            report.error(
                f"{location}.weather_evidence_ids",
                "Tips 中的具体天气状态必须引用同日、同城市天气证据",
            )
        if weather_evidence_ids:
            day_id = item.get("day_id")
            day = days.get(day_id)
            if not day:
                report.error(f"{location}.day_id", "天气证据引用需要有效的行程日期")
                continue
            weather = day.get("sidebar", {}).get("weather", {})
            observations = weather.get("observations", []) if isinstance(weather, dict) else []
            observation_by_evidence = {
                observation.get("evidence_id"): observation
                for observation in observations
                if isinstance(observation, dict) and _nonempty(observation.get("evidence_id"))
            }
            supported_terms: set[str] = set()
            for position, evidence_id in enumerate(weather_evidence_ids):
                ref_location = f"{location}.weather_evidence_ids[{position}]"
                observation = observation_by_evidence.get(evidence_id)
                if observation is None:
                    report.error(ref_location, "必须引用该 day 的天气 observation 证据")
                    continue
                condition = str(observation.get("condition") or "").strip()
                observation_terms = _specific_weather_terms(condition)
                matched_terms = observation_terms & trigger_weather_terms
                supported_terms.update(matched_terms)
                if trigger_weather_terms and not matched_terms:
                    report.error(ref_location, "引用的 observation.condition 不支持 trigger 中的天气状态")

                city_id = observation.get("city_id")
                city = cities.get(city_id, {})
                display_names = day.get("city_display_names", {})
                city_names = {
                    str(city.get("name") or "").strip(),
                    str(city.get("weather_city_name") or "").strip(),
                    str(observation.get("display_name") or "").strip(),
                    str(display_names.get(city_id) or "").strip()
                    if isinstance(display_names, dict)
                    else "",
                } - {""}
                if city_names and not any(city_name in trigger for city_name in city_names):
                    report.error(ref_location, "Tips 天气条件必须明确写出证据对应的城市")
            unsupported_terms = trigger_weather_terms - supported_terms
            if unsupported_terms:
                report.error(
                    f"{location}.trigger",
                    "Tips 天气状态缺少同源 observation.condition 支持: "
                    + "、".join(sorted(unsupported_terms)),
                )
    for day_id, day in days.items():
        _refs(day.get("decision_ids"), decisions, f"days[{day_id}].decision_ids", report)
    order = _require_list(tips.get("decision_order"), "tips.decision_order", report)
    if len(order) != len(set(order)):
        report.error("tips.decision_order", "不得重复")
    _refs(order, decisions, "tips.decision_order", report)
    if set(order) != set(decisions):
        report.error("tips.decision_order", "必须且仅包含所有关键决策")
    if not _nonempty(tips.get("overall_route") or tips.get("route_summary")):
        report.error("tips.overall_route", "必须概括总体路线逻辑")
    recheck_items = _require_list(tips.get("recheck_items"), "tips.recheck_items", report)
    for position, item in enumerate(recheck_items):
        if not _nonempty(item):
            report.error(f"tips.recheck_items[{position}]", "复核项必须是非空文本")
        elif PLANNED_WEATHER_REFRESH_RE.search(str(item)):
            report.error(
                f"tips.recheck_items[{position}]",
                "规划天气仅记录本次查询快照，不生成 72h/24h 天气刷新项",
            )
    return decisions


def _validate_discovery_assistant(
    packet: dict[str, Any],
    research: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    cities: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    context: ValidationContext,
    report: Report,
) -> dict[str, Any]:
    location = "research.discovery_assistant"
    assistant = _require_object(research.get("discovery_assistant"), location, report)
    if assistant.get("policy") != "required":
        report.error(f"{location}.policy", "默认前置策略必须是 required")
    status = assistant.get("status")
    if status not in DISCOVERY_ASSISTANT_STATUSES:
        report.error(
            f"{location}.status",
            "必须是 complete / blocked_user_action / user_overridden",
        )
    if assistant.get("provider") != DIANDIAN_PROVIDER:
        report.error(f"{location}.provider", f"必须是 {DIANDIAN_PROVIDER}")
    if assistant.get("entry_url") != DIANDIAN_ENTRY_URL:
        report.error(
            f"{location}.entry_url",
            f"点点固定入口必须是 {DIANDIAN_ENTRY_URL}",
        )
    destination_city_ids = set(
        packet.get("trip", {}).get("destination_city_ids", [])
        if isinstance(packet.get("trip"), dict)
        else []
    )

    scope_rows = _require_list(assistant.get("scopes"), f"{location}.scopes", report)
    scopes = _index_unique(scope_rows, f"{location}.scopes", report)
    destination_cities_in_scopes: set[str] = set()
    scoped_place_ids: set[str] = set()
    scope_city_ids: dict[str, set[str]] = {}
    destination_scope_by_place: dict[str, str] = {}
    for scope_id, scope in scopes.items():
        scope_location = f"{location}.scopes[{scope_id}]"
        scope_kind = scope.get("kind")
        if scope_kind not in {"destination_city", "touring_region"}:
            report.error(f"{scope_location}.kind", "必须是 destination_city 或 touring_region")
        if not _nonempty(scope.get("label")):
            report.error(f"{scope_location}.label", "必须记录可识别的调研范围名称")
        city_ids = _require_list(scope.get("city_ids"), f"{scope_location}.city_ids", report)
        if not city_ids:
            report.error(f"{scope_location}.city_ids", "必须关联至少一个目的地城市")
        if len(city_ids) != len(set(city_ids)):
            report.error(f"{scope_location}.city_ids", "城市引用应去重")
        _refs(city_ids, cities, f"{scope_location}.city_ids", report)
        scope_city_ids[scope_id] = set(city_ids)
        place_ids = _require_list(scope.get("place_ids"), f"{scope_location}.place_ids", report)
        if not place_ids:
            report.error(f"{scope_location}.place_ids", "每个调研范围必须关联至少一个已保留 POI")
        if len(place_ids) != len(set(place_ids)):
            report.error(f"{scope_location}.place_ids", "地点引用应去重")
        _refs(place_ids, places, f"{scope_location}.place_ids", report)
        for position, place_id in enumerate(place_ids):
            place = places.get(place_id, {})
            retained = (
                _planning_role(packet, str(place_id), place) in PLANNING_ROLES
                if packet.get("schema_version") == "6.2"
                else place.get("selected") is True
            )
            if not retained or place.get("research_tier") == "transport_only":
                report.error(
                    f"{scope_location}.place_ids[{position}]",
                    "调研范围只关联地点收集中的 core / standard POI",
                )
            else:
                scoped_place_ids.add(place_id)
            place_city_id = place.get("city_id")
            if scope_kind == "destination_city":
                if len(city_ids) == 1 and place_city_id != city_ids[0]:
                    report.error(
                        f"{scope_location}.place_ids[{position}]",
                        "destination_city 范围中的地点 city_id 需要与 scope.city_ids 中的唯一城市一致",
                    )
                previous_scope_id = destination_scope_by_place.get(place_id)
                if previous_scope_id and previous_scope_id != scope_id:
                    report.error(
                        f"{scope_location}.place_ids[{position}]",
                        f"每个 POI 只归入一个 destination_city scope；已归入 {previous_scope_id}",
                    )
                else:
                    destination_scope_by_place[place_id] = scope_id
            elif scope_kind == "touring_region" and place_city_id not in scope_city_ids[scope_id]:
                report.error(
                    f"{scope_location}.place_ids[{position}]",
                    "touring_region 范围中的地点 city_id 需要包含在 scope.city_ids 中",
                )
        if scope_kind == "destination_city":
            if len(city_ids) != 1:
                report.error(f"{scope_location}.city_ids", "destination_city 范围必须对应一个城市")
            destination_cities_in_scopes.update(city_ids)

    eligible_place_ids = {
        place_id
        for place_id, place in places.items()
        if (
            _planning_role(packet, place_id, place) in PLANNING_ROLES
            if packet.get("schema_version") == "6.2"
            else place.get("selected") is True
        )
        and place.get("research_tier") != "transport_only"
    }
    unscoped_place_ids = eligible_place_ids - scoped_place_ids
    if status == "complete" and unscoped_place_ids:
        report.error(
            f"{location}.scopes",
            "所有已保留 POI 必须归入目的地或独立游览范围: "
            + ", ".join(sorted(unscoped_place_ids)),
        )

    search_rows = _require_list(assistant.get("searches"), f"{location}.searches", report)
    searches = _index_unique(search_rows, f"{location}.searches", report)
    planned_dimensions: set[str] = set()
    for search_id, search in searches.items():
        search_location = f"{location}.searches[{search_id}]"
        dimension = search.get("dimension")
        if dimension not in DISCOVERY_SEARCH_DIMENSIONS:
            report.error(
                f"{search_location}.dimension",
                "必须是 destination_landscape / route_timing / stay_food_logistics / scenario_specific",
            )
        else:
            planned_dimensions.add(dimension)
        topic = search.get("topic")
        if topic not in DISCOVERY_SEARCH_TOPICS:
            report.error(
                f"{search_location}.topic",
                "必须是 overview / route / lodging / food / parking / ticket / scenario",
            )
        elif dimension in DISCOVERY_SEARCH_DIMENSIONS and DISCOVERY_TOPIC_DIMENSION[topic] != dimension:
            report.error(
                f"{search_location}.topic",
                f"{topic} 应与 dimension={DISCOVERY_TOPIC_DIMENSION[topic]} 配对",
            )
        query = str(search.get("query") or "").strip()
        compact_query = re.sub(r"\s+", "", query)
        if not query:
            report.error(f"{search_location}.query", "必须记录点点检索关键词")
        else:
            if not DISCOVERY_QUERY_MIN_CHARS <= len(compact_query) <= DISCOVERY_QUERY_MAX_CHARS:
                report.error(
                    f"{search_location}.query",
                    f"去除空白后的关键词检索式必须为 {DISCOVERY_QUERY_MIN_CHARS}–{DISCOVERY_QUERY_MAX_CHARS} 个字符",
                )
            if re.search(r"[?？！!。；;\n\r]", query) or DISCOVERY_QUERY_DIALOGUE_RE.search(query):
                report.error(
                    f"{search_location}.query",
                    "点点使用目的地+单一主题的短关键词检索式，不含疑问标点或对话式动词",
                )
        location_terms = _require_list(
            search.get("location_terms"),
            f"{search_location}.location_terms",
            report,
        )
        if not location_terms or not all(_nonempty(item) for item in location_terms):
            report.error(
                f"{search_location}.location_terms",
                "必须记录 query 中的至少一个地名或景点名",
            )
        for position, term in enumerate(location_terms):
            if not _nonempty(term):
                continue
            normalized_term = re.sub(r"\s+", "", str(term))
            if normalized_term not in compact_query:
                report.error(
                    f"{search_location}.location_terms[{position}]",
                    "地名或景点名必须出现在 query 中",
                )
        brief_basis = _require_list(search.get("brief_basis"), f"{search_location}.brief_basis", report)
        if not brief_basis or not all(_nonempty(item) for item in brief_basis):
            report.error(f"{search_location}.brief_basis", "必须记录至少一项简报依据")
        scope_ids = _require_list(
            search.get("scope_ids"),
            f"{search_location}.scope_ids",
            report,
        )
        if not scope_ids:
            report.error(f"{search_location}.scope_ids", "必须覆盖至少一个目的地或独立游览范围")
        if len(scope_ids) != len(set(scope_ids)):
            report.error(f"{search_location}.scope_ids", "调研范围引用应去重")
        _refs(scope_ids, scopes, f"{search_location}.scope_ids", report)
        for scope_id in scope_ids:
            if scope_id not in scopes:
                continue
            scope = scopes[scope_id]
            scope_names = {str(scope.get("label") or "").strip()}
            for city_id in scope.get("city_ids", []):
                if city_id not in cities:
                    continue
                scope_names.update(
                    {
                        str(cities[city_id].get("name") or "").strip(),
                        str(cities[city_id].get("province") or "").strip(),
                    }
                )
            scope_names.update(
                str(places[place_id].get("name") or "").strip()
                for place_id in scope.get("place_ids", [])
                if place_id in places
            )
            normalized_terms = [
                re.sub(r"\s+", "", str(term or ""))
                for term in location_terms
                if _nonempty(term)
            ]
            normalized_scope_names = [
                re.sub(r"\s+", "", candidate)
                for candidate in scope_names
                if candidate
            ]
            if not any(
                term in candidate or candidate in term
                for term in normalized_terms
                for candidate in normalized_scope_names
            ):
                report.error(
                    f"{search_location}.location_terms",
                    f"地名或景点名必须覆盖关联 scope={scope_id}",
                )

    session_rows = _require_list(assistant.get("sessions"), f"{location}.sessions", report)
    sessions = _index_unique(session_rows, f"{location}.sessions", report)
    complete_sessions_by_search: dict[str, list[str]] = {}
    session_note_identities: dict[str, set[tuple[str, str]]] = {}
    session_scope_ids: dict[str, set[str]] = {}
    session_dimensions: dict[str, str] = {}
    claims: dict[str, dict[str, Any]] = {}
    claim_note_identities: dict[str, set[tuple[str, str]]] = {}
    claim_session_ids: dict[str, str] = {}
    claim_scope_ids: dict[str, set[str]] = {}
    claim_dimensions: dict[str, str] = {}
    claim_topics: dict[str, str] = {}
    complete_claim_ids: set[str] = set()
    refinement_sessions_by_search: dict[str, list[str]] = {}
    refinement_edges: dict[str, str] = {}
    snapshot_refs: dict[str, str] = {}
    snapshot_fingerprints: dict[str, str] = {}
    aggregate_corroborated_claim_ids: set[str] = set()
    redbook_notes_by_source_id: dict[str, list[tuple[str, dict[str, Any], tuple[str, str]]]] = {}
    for evidence_id, evidence_item in evidence.items():
        audit = evidence_item.get("read_audit")
        identity = _xhs_evidence_identity(evidence_item)
        if (
            not _qualifying_xhs_note(evidence_item)
            or not isinstance(audit, dict)
            or audit.get("provider") != REDBOOK_PROVIDER
            or identity is None
        ):
            continue
        redbook_notes_by_source_id.setdefault(identity[0], []).append(
            (evidence_id, evidence_item, identity)
        )
    research_completed_at = None
    workflow = packet.get("workflow")
    if isinstance(workflow, dict) and _nonempty(workflow.get("research_completed_at")):
        try:
            research_completed_at = dt.datetime.fromisoformat(workflow["research_completed_at"])
        except ValueError:
            pass
    for session_id, session in sessions.items():
        session_location = f"{location}.sessions[{session_id}]"
        search_id = session.get("search_id")
        if search_id not in searches:
            report.error(f"{session_location}.search_id", f"检索式引用不存在: {search_id}")
        else:
            session_scope_ids[session_id] = set(searches[search_id].get("scope_ids", []))
            session_dimensions[session_id] = str(searches[search_id].get("dimension") or "")
        session_status = session.get("status")
        if session_status not in DISCOVERY_SESSION_STATUSES:
            report.error(f"{session_location}.status", "必须是 complete 或 needs_refinement")
        elif search_id in searches and session_status == "complete":
            complete_sessions_by_search.setdefault(search_id, []).append(session_id)
        elif search_id in searches and session_status == "needs_refinement":
            refinement_sessions_by_search.setdefault(search_id, []).append(session_id)
        searched_at = _parse_datetime(session.get("searched_at"), f"{session_location}.searched_at", report)
        if searched_at and research_completed_at and searched_at > research_completed_at:
            report.error(f"{session_location}.searched_at", "检索时间必须早于或等于调研完成时间")
        snapshot_ref = str(session.get("answer_snapshot_ref") or "")
        snapshot_location = f"{session_location}.answer_snapshot_ref"
        snapshot_path = _validate_snapshot_ref(
            snapshot_ref,
            PRIVATE_DIANDIAN_SNAPSHOT_RE,
            snapshot_location,
            "必须引用 research/xhs/<job>/diandian/<session>.<json|md|html|png> 私有快照",
            context,
            report,
        )
        if PRIVATE_DIANDIAN_SNAPSHOT_RE.match(snapshot_ref):
            if Path(snapshot_ref).stem != session_id:
                report.error(snapshot_location, "快照文件名必须与点点 session.id 一致")
            previous_session = snapshot_refs.get(snapshot_ref)
            if previous_session:
                report.error(
                    snapshot_location,
                    f"不同点点会话必须使用独立快照，当前与 {previous_session} 复用同一引用",
                )
            else:
                snapshot_refs[snapshot_ref] = session_id
        if snapshot_path is not None:
            try:
                fingerprint = hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
            except OSError:
                fingerprint = ""
            previous_session = snapshot_fingerprints.get(fingerprint) if fingerprint else None
            if previous_session:
                report.error(
                    snapshot_location,
                    f"不同点点会话的快照内容必须独立，当前与 {previous_session} 内容完全相同",
                )
            elif fingerprint:
                snapshot_fingerprints[fingerprint] = session_id
        recalled_rows = _require_list(
            session.get("recalled_notes"),
            f"{session_location}.recalled_notes",
            report,
        )
        identities: set[tuple[str, str]] = set()
        note_identities_by_source_id: dict[str, tuple[str, str]] = {}
        for position, raw_note in enumerate(recalled_rows):
            note = _require_object(raw_note, f"{session_location}.recalled_notes[{position}]", report)
            note_location = f"{session_location}.recalled_notes[{position}]"
            source_note_id = str(note.get("source_note_id") or "").strip()
            canonical_url = str(note.get("canonical_url") or "").strip()
            if not source_note_id:
                report.error(f"{note_location}.source_note_id", "必须记录原帖稳定 ID")
            if not canonical_url or canonical_url != _canonical_url(canonical_url):
                report.error(f"{note_location}.canonical_url", "必须是不带 query 或 fragment 的规范化链接")
            elif not XHS_NOTE_URL_RE.match(canonical_url):
                report.error(f"{note_location}.canonical_url", "必须是小红书单篇原帖链接")
            url_note_id = _xhs_note_id_from_url(canonical_url)
            if source_note_id and url_note_id and source_note_id != url_note_id:
                report.error(f"{note_location}.source_note_id", "必须与 canonical_url 中的原帖 ID 一致")
            if source_note_id and canonical_url:
                identity = (source_note_id, _canonical_url(canonical_url))
                if identity in identities:
                    report.error(note_location, "同一会话的召回原帖身份应去重")
                previous_identity = note_identities_by_source_id.get(source_note_id)
                if previous_identity and previous_identity != identity:
                    report.error(note_location, "同一原帖 ID 在会话中必须保持唯一规范化链接")
                identities.add(identity)
                note_identities_by_source_id[source_note_id] = identity
        if recalled_rows and snapshot_path is not None:
            if snapshot_path.suffix.casefold() not in {".json", ".md", ".html"}:
                report.error(
                    f"{session_location}.recalled_notes",
                    "点点直接召回链使用可检索的 json/md/html 快照核对稳定原帖身份",
                )
            else:
                try:
                    snapshot_text = snapshot_path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    snapshot_text = ""
                for source_note_id, identity in note_identities_by_source_id.items():
                    if source_note_id not in snapshot_text and identity[1] not in snapshot_text:
                        report.error(
                            f"{session_location}.recalled_notes",
                            f"点点快照中未找到直接召回原帖 {source_note_id}；Redbook 直搜结果使用 corroborating_note_ids 链路",
                        )
        session_note_identities[session_id] = identities

        claim_rows = _require_list(
            session.get("answer_claims"),
            f"{session_location}.answer_claims",
            report,
        )
        local_claims = _index_unique(claim_rows, f"{session_location}.answer_claims", report)
        for claim_id, claim in local_claims.items():
            claim_location = f"{session_location}.answer_claims[{claim_id}]"
            if claim_id in claims:
                report.error(f"{claim_location}.id", "点点回答 claim ID 必须在工作包内全局唯一")
                continue
            claims[claim_id] = claim
            claim_session_ids[claim_id] = session_id
            claim_scope_ids[claim_id] = set(session_scope_ids.get(session_id, set()))
            claim_dimensions[claim_id] = session_dimensions.get(session_id, "")
            search_topic = str(searches.get(search_id, {}).get("topic") or "")
            claim_topic = str(claim.get("topic") or "")
            claim_topics[claim_id] = claim_topic
            if claim_topic != search_topic:
                report.error(
                    f"{claim_location}.topic",
                    f"必须与所属检索式 topic={search_topic} 一致",
                )
            if session_status == "complete":
                complete_claim_ids.add(claim_id)
            if not _nonempty(claim.get("summary")):
                report.error(f"{claim_location}.summary", "必须记录点点回答中的可查证摘要")
            claim_identities: set[tuple[str, str]] = set()
            if recalled_rows:
                if claim.get("corroborating_note_ids") not in (None, []):
                    report.error(
                        f"{claim_location}.corroborating_note_ids",
                        "存在点点直接召回原帖时，claim 使用 recalled_note_ids 链路",
                    )
                recalled_note_ids = _require_list(
                    claim.get("recalled_note_ids"),
                    f"{claim_location}.recalled_note_ids",
                    report,
                )
                if not recalled_note_ids or not all(_nonempty(item) for item in recalled_note_ids):
                    report.error(f"{claim_location}.recalled_note_ids", "每个直接召回 claim 必须关联至少一篇召回原帖")
                if len(recalled_note_ids) != len(set(recalled_note_ids)):
                    report.error(f"{claim_location}.recalled_note_ids", "claim 中的原帖 ID 应去重")
                for position, source_note_id in enumerate(recalled_note_ids):
                    identity = note_identities_by_source_id.get(source_note_id)
                    if identity is None:
                        report.error(
                            f"{claim_location}.recalled_note_ids[{position}]",
                            "claim 引用的原帖 ID 必须存在于同一会话 recalled_notes",
                        )
                    else:
                        claim_identities.add(identity)
            else:
                if claim.get("recalled_note_ids") not in (None, []):
                    report.error(
                        f"{claim_location}.recalled_note_ids",
                        "点点未暴露稳定单篇链接时，claim 使用 corroborating_note_ids 链路",
                    )
                corroborating_note_ids = _require_list(
                    claim.get("corroborating_note_ids"),
                    f"{claim_location}.corroborating_note_ids",
                    report,
                )
                if not corroborating_note_ids or not all(
                    _nonempty(item) for item in corroborating_note_ids
                ):
                    report.error(
                        f"{claim_location}.corroborating_note_ids",
                        "聚合回答 claim 必须关联至少一篇后续 Redbook 已回读原帖",
                    )
                if len(corroborating_note_ids) != len(set(corroborating_note_ids)):
                    report.error(
                        f"{claim_location}.corroborating_note_ids",
                        "claim 中的后续佐证原帖 ID 应去重",
                    )
                corroboration_valid = bool(corroborating_note_ids) and all(
                    _nonempty(item) for item in corroborating_note_ids
                ) and len(corroborating_note_ids) == len(set(corroborating_note_ids))
                for position, source_note_id in enumerate(corroborating_note_ids):
                    matches = redbook_notes_by_source_id.get(str(source_note_id), [])
                    if len(matches) != 1:
                        corroboration_valid = False
                        report.error(
                            f"{claim_location}.corroborating_note_ids[{position}]",
                            "必须精确指向一篇由 xiaohongshu-redbook 后续回读的合格单篇原帖",
                        )
                        continue
                    _, evidence_item, identity = matches[0]
                    audit = evidence_item.get("read_audit", {})
                    rechecked_at = None
                    if not _nonempty(audit.get("rechecked_at")) or not _nonempty(
                        audit.get("recheck_receipt_ref")
                    ):
                        corroboration_valid = False
                        report.error(
                            f"{claim_location}.corroborating_note_ids[{position}]",
                            "聚合回答的后续 Redbook 原帖必须记录 rechecked_at 与 recheck_receipt_ref",
                        )
                        continue
                    try:
                        rechecked_at = dt.datetime.fromisoformat(str(audit.get("rechecked_at")))
                    except ValueError:
                        pass
                    if rechecked_at is None or rechecked_at.tzinfo is None:
                        corroboration_valid = False
                        report.error(
                            f"{claim_location}.corroborating_note_ids[{position}]",
                            "聚合回答的后续 Redbook 回读时间必须是带时区的 ISO 8601 日期时间",
                        )
                        continue
                    if searched_at and rechecked_at <= searched_at:
                        corroboration_valid = False
                        report.error(
                            f"{claim_location}.corroborating_note_ids[{position}]",
                            "聚合回答的佐证原帖必须在该点点会话后由 Redbook 再次回读",
                        )
                        continue
                    claim_identities.add(identity)
                if session_status == "complete" and corroboration_valid:
                    aggregate_corroborated_claim_ids.add(claim_id)
            claim_note_identities[claim_id] = claim_identities
        if session_status == "complete":
            if not local_claims:
                report.error(
                    f"{session_location}.answer_claims",
                    "完成会话必须拆分至少一条可追溯 claim",
                )
            if not recalled_rows:
                reported_count = session.get("reported_synthesis_note_count")
                if (
                    not isinstance(reported_count, int)
                    or isinstance(reported_count, bool)
                    or reported_count < 1
                ):
                    report.error(
                        f"{session_location}.reported_synthesis_note_count",
                        "点点仅暴露聚合回答时，记录页面展示的正整数综合笔记数",
                    )
            if session.get("refinement_reason") is not None:
                report.error(f"{session_location}.refinement_reason", "complete 会话使用 null 或省略")
            if session.get("refined_to_search_id") is not None:
                report.error(f"{session_location}.refined_to_search_id", "complete 会话使用 null 或省略")
        elif session_status == "needs_refinement":
            if not _nonempty(session.get("refinement_reason")):
                report.error(
                    f"{session_location}.refinement_reason",
                    "空回答或无可回读原帖时记录收窄关键词的原因",
                )
            if local_claims:
                report.error(
                    f"{session_location}.answer_claims",
                    "needs_refinement 会话保留空 claim 列表，收窄关键词后再生成 claim",
                )
            refined_to_search_id = session.get("refined_to_search_id")
            if refined_to_search_id not in searches:
                report.error(
                    f"{session_location}.refined_to_search_id",
                    f"必须指向已记录的更具体检索式: {refined_to_search_id}",
                )
            elif refined_to_search_id == search_id:
                report.error(f"{session_location}.refined_to_search_id", "收窄检索式不得指向自身")
            elif search_id in searches:
                source_search = searches[search_id]
                target_search = searches[refined_to_search_id]
                if source_search.get("dimension") != target_search.get("dimension"):
                    report.error(f"{session_location}.refined_to_search_id", "收窄检索保持相同 dimension/topic")
                if source_search.get("topic") != target_search.get("topic"):
                    report.error(f"{session_location}.refined_to_search_id", "收窄检索保持相同 dimension/topic")
                source_scopes = set(source_search.get("scope_ids", []))
                target_scopes = set(target_search.get("scope_ids", []))
                if not target_scopes or not target_scopes <= source_scopes:
                    report.error(f"{session_location}.refined_to_search_id", "收窄检索的 scope_ids 应是原范围的子集")
                if len(re.sub(r"\s+", "", str(target_search.get("query") or ""))) >= len(
                    re.sub(r"\s+", "", str(source_search.get("query") or ""))
                ):
                    report.warn(
                        f"{session_location}.refined_to_search_id",
                        "请人工确认新关键词已通过地名或主题进一步收窄",
                    )
                refinement_edges[str(search_id)] = str(refined_to_search_id)
        reported_count = session.get("reported_synthesis_note_count")
        if reported_count is not None and (
            not isinstance(reported_count, int) or isinstance(reported_count, bool) or reported_count < 1
        ):
            report.error(
                f"{session_location}.reported_synthesis_note_count",
                "平台展示的综合笔记数必须是正整数",
            )

    override = assistant.get("override")
    if status == "user_overridden":
        override_object = _require_object(override, f"{location}.override", report)
        if override_object.get("user_explicit") is not True:
            report.error(f"{location}.override.user_explicit", "必须记录用户当次明确覆盖")
        if not _nonempty(override_object.get("reason")):
            report.error(f"{location}.override.reason", "必须记录覆盖理由")
        _parse_datetime(override_object.get("recorded_at"), f"{location}.override.recorded_at", report)
    elif override is not None:
        report.error(f"{location}.override", "complete 或 blocked_user_action 状态使用 null")

    for search_id, refinement_session_ids in refinement_sessions_by_search.items():
        if len(refinement_session_ids) > 2:
            report.error(
                f"{location}.searches[{search_id}]",
                "同一必需检索最多保留两次定向收窄；仍无可回读原帖时进入 blocked_user_action 或记录用户覆盖",
            )

    for start_search_id in refinement_edges:
        seen_search_ids: set[str] = set()
        current_search_id = start_search_id
        while current_search_id in refinement_edges:
            if current_search_id in seen_search_ids:
                report.error(
                    f"{location}.searches[{start_search_id}]",
                    "关键词收窄链必须最终到达 complete 检索且不得成环",
                )
                break
            seen_search_ids.add(current_search_id)
            current_search_id = refinement_edges[current_search_id]
        if current_search_id not in complete_sessions_by_search:
            report.error(
                f"{location}.searches[{start_search_id}]",
                "关键词收窄链必须最终到达有 complete 会话的检索式",
            )

    if status == "complete":
        complete_search_ids = set(complete_sessions_by_search)
        complete_dimensions = {
            str(searches[search_id].get("dimension") or "")
            for search_id in complete_search_ids
            if search_id in searches
        }
        missing_dimensions = REQUIRED_DISCOVERY_DIMENSIONS - complete_dimensions
        if missing_dimensions:
            report.error(
                f"{location}.searches",
                "完整关键词检索矩阵必须覆盖 " + " / ".join(sorted(missing_dimensions)),
            )
        for search_id in searches:
            if search_id not in complete_sessions_by_search and search_id not in refinement_edges:
                report.error(
                    f"{location}.searches[{search_id}]",
                    "每条计划检索必须有 complete 会话或指向已完成的收窄链",
                )
        missing_destination_cities = destination_city_ids - destination_cities_in_scopes
        if missing_destination_cities:
            report.error(
                f"{location}.scopes",
                "每个目的地城市必须建立 destination_city 调研范围: "
                + ", ".join(sorted(missing_destination_cities)),
            )
        completed_scope_ids = {
            scope_id
            for search_id, session_ids in complete_sessions_by_search.items()
            if session_ids
            for scope_id in searches.get(search_id, {}).get("scope_ids", [])
        }
        complete_scope_ids_by_topic = {
            topic: {
                scope_id
                for search_id, session_ids in complete_sessions_by_search.items()
                if session_ids and searches.get(search_id, {}).get("topic") == topic
                for scope_id in searches.get(search_id, {}).get("scope_ids", [])
            }
            for topic in DISCOVERY_SEARCH_TOPICS
        }
        for scope_id, scope in scopes.items():
            if scope.get("kind") == "destination_city":
                if scope_id not in complete_scope_ids_by_topic["overview"]:
                    report.error(
                        f"{location}.scopes[{scope_id}]",
                        "每个 destination_city 至少使用一条 overview 短关键词完成点点目的地全景发现",
                    )
            elif scope_id not in completed_scope_ids:
                report.error(
                    f"{location}.scopes[{scope_id}]",
                    "touring_region 范围需要至少一个 complete 会话",
                )
        if len(destination_city_ids) > 1:
            cross_destination_route_search_ids = {
                search_id
                for search_id, session_ids in complete_sessions_by_search.items()
                if session_ids
                and searches.get(search_id, {}).get("dimension") == "route_timing"
                and destination_city_ids
                <= {
                    city_id
                    for scope_id in searches.get(search_id, {}).get("scope_ids", [])
                    for city_id in scope_city_ids.get(scope_id, set())
                }
            }
            if not cross_destination_route_search_ids:
                report.error(
                    f"{location}.searches",
                    "多目的地行程需要一条 complete route_timing 短关键词，其 scope.city_ids 并集覆盖全部 trip.destination_city_ids",
                )
            cross_destination_route_claim_ids = {
                claim_id
                for claim_id in complete_claim_ids
                if claim_dimensions.get(claim_id) == "route_timing"
                and destination_city_ids
                <= {
                    city_id
                    for scope_id in claim_scope_ids.get(claim_id, set())
                    for city_id in scope_city_ids.get(scope_id, set())
                }
            }
            if not cross_destination_route_claim_ids:
                report.error(
                    f"{location}.sessions",
                    "多目的地行程需要一条 complete route_timing claim，其 scope.city_ids 并集覆盖全部 trip.destination_city_ids",
                )

    research_status = research.get("status")
    if status == "blocked_user_action" and research_status != "blocked_user_action":
        report.error(
            f"{location}.status",
            "点点访问受阻时 research.status 必须同步为 blocked_user_action",
        )
    if research_status == "complete" and status not in {"complete", "user_overridden"}:
        report.error(
            f"{location}.status",
            "正式规划前必须完成点点前置发现或记录用户当次覆盖",
        )

    recalled_count = len({identity for identities in session_note_identities.values() for identity in identities})
    report.metrics["xiaohongshu_discovery_assistant"] = {
        "status": status,
        "search_count": len(searches),
        "completed_search_count": len(complete_sessions_by_search),
        "session_count": len(sessions),
        "aggregate_corroborated_session_count": len(
            {
                claim_session_ids[claim_id]
                for claim_id in aggregate_corroborated_claim_ids
                if claim_id in claim_session_ids
            }
        ),
        "needs_refinement_session_count": sum(
            session.get("status") == "needs_refinement" for session in sessions.values()
        ),
        "recalled_note_count": recalled_count,
        "linked_recalled_note_count": 0,
        "linked_claim_count": 0,
    }
    return {
        "status": status,
        "scopes": scopes,
        "searches": searches,
        "sessions": sessions,
        "session_note_identities": session_note_identities,
        "claims": claims,
        "claim_note_identities": claim_note_identities,
        "claim_session_ids": claim_session_ids,
        "claim_scope_ids": claim_scope_ids,
        "claim_dimensions": claim_dimensions,
        "claim_topics": claim_topics,
        "scope_city_ids": scope_city_ids,
        "complete_claim_ids": complete_claim_ids,
        "aggregate_corroborated_claim_ids": aggregate_corroborated_claim_ids,
    }


def _validate_original_note_access(
    research: dict[str, Any], report: Report
) -> dict[str, Any]:
    location = "research.original_note_access"
    access = _require_object(research.get("original_note_access"), location, report)
    status = access.get("status")
    if status not in {"available", "blocked_user_action"}:
        report.error(f"{location}.status", "必须是 available 或 blocked_user_action")
    provider_rows = _require_list(access.get("providers"), f"{location}.providers", report)
    providers: dict[str, dict[str, Any]] = {}
    available_providers: set[str] = set()
    for position, raw_provider in enumerate(provider_rows):
        provider = _require_object(raw_provider, f"{location}.providers[{position}]", report)
        provider_location = f"{location}.providers[{position}]"
        provider_name = provider.get("provider")
        if not _nonempty(provider_name):
            report.error(f"{provider_location}.provider", "必须记录适配器名称")
            continue
        if provider_name in providers:
            report.error(f"{provider_location}.provider", f"适配器重复: {provider_name}")
        providers[provider_name] = provider
        if provider_name not in ORIGINAL_NOTE_PROVIDER_VERSIONS:
            report.error(
                f"{provider_location}.provider",
                "必须使用已注册的原帖回读适配器",
            )
        adapter_version = provider.get("adapter_version")
        if (
            provider_name in ORIGINAL_NOTE_PROVIDER_VERSIONS
            and adapter_version not in ORIGINAL_NOTE_PROVIDER_VERSIONS[provider_name]
        ):
            report.error(
                f"{provider_location}.adapter_version",
                "必须与已注册适配器契约版本一致",
            )
        capabilities = _require_list(
            provider.get("capabilities"),
            f"{provider_location}.capabilities",
            report,
        )
        if len(capabilities) != len(set(capabilities)):
            report.error(f"{provider_location}.capabilities", "能力标记应去重")
        missing_capabilities = ORIGINAL_NOTE_REQUIRED_CAPABILITIES - set(capabilities)
        if missing_capabilities:
            report.error(
                f"{provider_location}.capabilities",
                "原帖适配器必须具备 read 与 snapshot 能力",
            )
        _parse_datetime(
            provider.get("checked_at"),
            f"{provider_location}.checked_at",
            report,
        )
        provider_status = provider.get("status")
        if provider_status not in {"available", "unavailable"}:
            report.error(f"{provider_location}.status", "必须是 available 或 unavailable")
        elif provider_status == "available":
            available_providers.add(provider_name)
        elif not _nonempty(provider.get("reason")):
            report.error(f"{provider_location}.reason", "不可用适配器必须记录原因")
    if not providers:
        report.error(f"{location}.providers", "必须记录至少一个已探测的原帖回读适配器")

    selected_provider = access.get("selected_provider")
    if status == "available":
        if not available_providers:
            report.error(f"{location}.status", "available 状态必须存在至少一个可回读适配器")
        if selected_provider not in available_providers:
            report.error(
                f"{location}.selected_provider",
                "必须选择 providers 中状态为 available 的原帖回读适配器",
            )
        if REDBOOK_PROVIDER in available_providers and selected_provider != REDBOOK_PROVIDER:
            report.error(
                f"{location}.selected_provider",
                "Redbook whoami 成功且状态为 available 时作为首选结构化原帖 Provider",
            )
    elif status == "blocked_user_action":
        if available_providers:
            report.error(
                f"{location}.status",
                "仍有可回读适配器时应继续调研并选择该适配器",
            )
        if selected_provider is not None:
            report.error(f"{location}.selected_provider", "全部适配器不可用时使用 null")
        if research.get("status") != "blocked_user_action":
            report.error(
                f"{location}.status",
                "所有原帖回读适配器不可用时 research.status 必须同步为 blocked_user_action",
            )
    if research.get("status") == "complete" and status != "available":
        report.error(f"{location}.status", "正式规划前必须有可用的原帖逐篇回读路径")

    report.metrics["xiaohongshu_original_note_access"] = {
        "status": status,
        "probed_provider_count": len(providers),
        "available_provider_count": len(available_providers),
        "selected_provider": selected_provider,
    }
    return {
        "status": status,
        "providers": providers,
        "available_providers": available_providers,
        "selected_provider": selected_provider,
    }


def _validate_candidate_evaluations(
    packet: dict[str, Any],
    research: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    cities: dict[str, dict[str, Any]],
    report: Report,
) -> None:
    """Keep the broad discovery pool internal while publishing every retained POI."""
    if packet.get("schema_version") != "6.2":
        return
    rows = _require_list(
        research.get("candidate_evaluations"),
        "research.candidate_evaluations",
        report,
    )
    evaluations = _index_unique(rows, "research.candidate_evaluations", report)
    retained_refs: list[str] = []
    for evaluation_id, evaluation in evaluations.items():
        location = f"research.candidate_evaluations[{evaluation_id}]"
        if not _nonempty(evaluation.get("candidate_name")):
            report.error(f"{location}.candidate_name", "必填")
        city_id = evaluation.get("city_id")
        if city_id not in cities:
            report.error(f"{location}.city_id", "必须引用 cities 中的城市")
        status = evaluation.get("status")
        if status not in {"retained", "excluded"}:
            report.error(f"{location}.status", "必须是 retained 或 excluded")
        if not _nonempty(evaluation.get("reason")):
            report.error(f"{location}.reason", "必须记录保留价值或排除依据")
        _refs(
            evaluation.get("evidence_ids", []),
            evidence,
            f"{location}.evidence_ids",
            report,
        )
        place_ref = evaluation.get("place_ref")
        if status == "retained":
            if place_ref not in places:
                report.error(f"{location}.place_ref", "retained 候选必须进入地点收集")
            else:
                retained_refs.append(str(place_ref))
        elif place_ref is not None:
            report.error(f"{location}.place_ref", "excluded 候选不进入公开地点收集")
    if len(retained_refs) != len(set(retained_refs)):
        report.error("research.candidate_evaluations", "每个已保留地点只对应一条 retained 评估")
    missing = sorted(set(places) - set(retained_refs))
    if missing:
        report.error(
            "research.candidate_evaluations",
            "缺少 retained 评估: " + ", ".join(missing),
        )


def _validate_image_batch(
    packet: dict[str, Any],
    research: dict[str, Any],
    places: dict[str, dict[str, Any]],
    authentic_image_place_ids: set[str],
    report: Report,
) -> None:
    if packet.get("schema_version") != "6.2":
        return
    batch = _require_object(research.get("image_batch"), "research.image_batch", report)
    status = batch.get("status")
    if status not in IMAGE_BATCH_STATUSES:
        report.error("research.image_batch.status", "必须是 complete / partial / not_run")
    if research.get("status") == "complete" and status != "complete":
        report.error("research.image_batch.status", "正式发布前图片批处理必须完成；无合适图片可记录为 failed 空结果")
    if batch.get("checked_at") is not None:
        _parse_datetime(batch.get("checked_at"), "research.image_batch.checked_at", report)
    processed = set(
        str(value)
        for value in _require_list(batch.get("processed_place_ids"), "research.image_batch.processed_place_ids", report)
    )
    verified = set(
        str(value)
        for value in _require_list(batch.get("verified_place_ids"), "research.image_batch.verified_place_ids", report)
    )
    failed = set(
        str(value)
        for value in _require_list(batch.get("failed_place_ids"), "research.image_batch.failed_place_ids", report)
    )
    unknown = sorted((processed | verified | failed) - set(places))
    if unknown:
        report.error("research.image_batch", "包含不存在的地点: " + ", ".join(unknown))
    if verified & failed:
        report.error("research.image_batch", "verified_place_ids 与 failed_place_ids 不得重叠")
    if (verified | failed) != processed:
        report.error("research.image_batch", "已处理地点必须归入 verified 或 failed")
    if verified != (authentic_image_place_ids & set(places)):
        report.error("research.image_batch.verified_place_ids", "必须与逐图核验通过的真实图片一致")
    if status == "complete" and processed != set(places):
        report.error("research.image_batch.processed_place_ids", "complete 状态需要遍历所有已保留地点")
    if status == "not_run" and processed:
        report.error("research.image_batch", "not_run 状态使用空的处理结果")


def _validate_research(
    packet: dict[str, Any],
    evidence: dict[str, dict[str, Any]],
    places: dict[str, dict[str, Any]],
    authentic_image_place_ids: set[str],
    cities: dict[str, dict[str, Any]],
    decisions: dict[str, dict[str, Any]],
    context: ValidationContext,
    report: Report,
) -> None:
    research = _require_object(packet.get("research"), "research", report)
    status = research.get("status")
    if status not in {"complete", "blocked_user_action"}:
        report.error("research.status", "必须是 complete 或 blocked_user_action")

    blocked_action = research.get("blocked_user_action")
    if status == "blocked_user_action":
        action = _require_object(blocked_action, "research.blocked_user_action", report)
        for field_name in ("platform", "reason", "requested_action"):
            if not _nonempty(action.get(field_name)):
                report.error(f"research.blocked_user_action.{field_name}", "必填")
        if action.get("platform") != "xiaohongshu":
            report.error("research.blocked_user_action.platform", "UGC 门禁的用户协助平台必须是 xiaohongshu")
        report.error("research.status", "需要用户协助完成小红书访问后才能正式排线或发布")
    elif blocked_action is not None:
        report.error("research.blocked_user_action", "调研完成时该字段使用 null")

    _validate_candidate_evaluations(packet, research, evidence, places, cities, report)
    _validate_image_batch(packet, research, places, authentic_image_place_ids, report)

    discovery_audit = _validate_discovery_assistant(
        packet,
        research,
        evidence,
        cities,
        places,
        context,
        report,
    )
    assistant_status = discovery_audit["status"]
    discovery_claims = discovery_audit["claims"]
    claim_note_identities = discovery_audit["claim_note_identities"]
    claim_scope_ids = discovery_audit["claim_scope_ids"]
    claim_dimensions = discovery_audit["claim_dimensions"]
    claim_topics = discovery_audit["claim_topics"]
    complete_claim_ids = discovery_audit["complete_claim_ids"]
    original_note_access = _validate_original_note_access(research, report)
    access_providers = original_note_access["providers"]
    for evidence_id, item in evidence.items():
        if (
            item.get("source_type") != "ugc"
            or item.get("channel") != "xiaohongshu"
            or item.get("page_type") != "note"
        ):
            continue
        read_audit = item.get("read_audit")
        if not isinstance(read_audit, dict):
            continue
        provider_name = read_audit.get("provider")
        provider_record = access_providers.get(provider_name)
        if provider_record is None:
            report.error(
                f"evidence[{evidence_id}].read_audit.provider",
                "必须存在于 research.original_note_access.providers",
            )
            continue
        if read_audit.get("adapter_version") != provider_record.get("adapter_version"):
            report.error(
                f"evidence[{evidence_id}].read_audit.adapter_version",
                "必须与已探测 Provider 的契约版本一致",
            )

    application_rows = _require_list(research.get("applications"), "research.applications", report)
    applications = _index_unique(application_rows, "research.applications", report)
    applications_by_place: dict[str, list[dict[str, Any]]] = {}
    discovery_applications_by_scope: dict[str, list[dict[str, Any]]] = {}
    research_topics_by_scope: dict[str, set[str]] = {}
    valid_discovery_claim_ids_by_application: dict[str, set[str]] = {}
    applied_complete_claim_ids: set[str] = set()
    applied_complete_claim_ids_by_scope: dict[str, set[str]] = {}
    linked_recalled_identities: set[tuple[str, str]] = set()
    linked_claim_ids: set[str] = set()
    for identifier, application in applications.items():
        location = f"research.applications[{identifier}]"
        place_id = application.get("place_id")
        evidence_id = application.get("evidence_id")
        if place_id not in places:
            report.error(f"{location}.place_id", f"地点引用不存在: {place_id}")
        else:
            applications_by_place.setdefault(place_id, []).append(application)
        if evidence_id not in evidence:
            report.error(f"{location}.evidence_id", f"证据引用不存在: {evidence_id}")
        elif not _qualifying_xhs_note(evidence[evidence_id]):
            report.error(f"{location}.evidence_id", "研究应用必须引用合格的小红书自然体验单篇笔记")
        if application.get("applied_to") not in RESEARCH_APPLICATION_TARGETS:
            report.error(
                f"{location}.applied_to",
                "必须落到 tag / guide / parking / selection / timing / meal / lodging / image",
            )
        if not _nonempty(application.get("summary")):
            report.error(f"{location}.summary", "必须说明证据如何进入规划")
        if place_id in places and evidence_id in evidence:
            place_evidence = places[place_id].get("evidence_ids", [])
            if evidence_id not in place_evidence:
                report.error(f"{location}.evidence_id", "研究应用证据必须同时进入对应地点的 evidence_ids")

        discovery_claim_ids = _require_list(
            application.get("discovery_claim_ids", []),
            f"{location}.discovery_claim_ids",
            report,
        )
        if len(discovery_claim_ids) != len(set(discovery_claim_ids)):
            report.error(f"{location}.discovery_claim_ids", "点点 claim 引用应去重")
        _refs(
            discovery_claim_ids,
            discovery_claims,
            f"{location}.discovery_claim_ids",
            report,
        )
        explicit_research_topic = application.get("research_topic")
        if explicit_research_topic is not None and explicit_research_topic not in DISCOVERY_SEARCH_TOPICS:
            report.error(
                f"{location}.research_topic",
                "必须是 overview / route / lodging / food / parking / ticket / scenario",
            )
        application_claim_topics = {
            claim_topics[claim_id]
            for claim_id in discovery_claim_ids
            if claim_id in claim_topics
        }
        if len(application_claim_topics) > 1:
            report.error(f"{location}.discovery_claim_ids", "同一研究应用只承担一个 topic")
        linked_topic = next(iter(application_claim_topics), None)
        if (
            explicit_research_topic in DISCOVERY_SEARCH_TOPICS
            and linked_topic is not None
            and explicit_research_topic != linked_topic
        ):
            report.error(f"{location}.research_topic", "必须与所引点点 claim topic 一致")
        topic_by_application_target = {
            "guide": "overview",
            "timing": "route",
            "meal": "food",
            "lodging": "lodging",
            "parking": "parking",
        }
        target_topic = topic_by_application_target.get(
            str(application.get("applied_to") or "")
        )
        if (
            explicit_research_topic in DISCOVERY_SEARCH_TOPICS
            and target_topic is not None
            and explicit_research_topic != target_topic
        ):
            report.error(
                f"{location}.research_topic",
                f"必须与 applied_to 所表达的 topic={target_topic} 一致",
            )
        resolved_research_topic = (
            explicit_research_topic
            if explicit_research_topic in DISCOVERY_SEARCH_TOPICS
            else linked_topic
            or target_topic
        )
        if (
            resolved_research_topic in DISCOVERY_SEARCH_TOPICS
            and place_id in places
            and _planning_role(packet, str(place_id), places[place_id]) in STRICT_RESEARCH_ROLES
            and places[place_id].get("research_tier") != "transport_only"
            and evidence_id in evidence
            and _qualifying_xhs_note(evidence[evidence_id])
        ):
            for scope_id, scope in discovery_audit["scopes"].items():
                if place_id in scope.get("place_ids", []):
                    research_topics_by_scope.setdefault(scope_id, set()).add(
                        str(resolved_research_topic)
                    )
        if discovery_claim_ids and evidence_id in evidence:
            applied_to = application.get("applied_to")
            compatible_topics_by_target = {
                "parking": {"parking"},
                "lodging": {"lodging"},
                "meal": {"food"},
            }
            required_topics = compatible_topics_by_target.get(str(applied_to))
            if required_topics and any(
                claim_topics.get(claim_id) not in required_topics
                for claim_id in discovery_claim_ids
                if claim_id in discovery_claims
            ):
                report.error(
                    f"{location}.discovery_claim_ids",
                    f"{applied_to} 研究应用必须引用 topic={'/'.join(sorted(required_topics))} 的点点 claim",
                )
            evidence_identity = _xhs_evidence_identity(evidence[evidence_id])
            if evidence_identity is None:
                report.error(
                    f"{location}.evidence_id",
                    "带点点 claim 链的研究应用必须引用具有稳定原帖身份的小红书证据",
                )
            else:
                matching_claims = [
                    claim_id
                    for claim_id in discovery_claim_ids
                    if evidence_identity in claim_note_identities.get(claim_id, set())
                ]
                if len(matching_claims) != len(discovery_claim_ids):
                    report.error(
                        f"{location}.discovery_claim_ids",
                        "研究应用的原帖身份必须与所引点点 claim 的召回原帖一致；聚合模式则与后续佐证原帖一致",
                    )
                elif (
                    place_id in places
                    and _planning_role(packet, str(place_id), places[place_id]) in STRICT_RESEARCH_ROLES
                    and places[place_id].get("research_tier") != "transport_only"
                    and _qualifying_xhs_note(evidence[evidence_id])
                ):
                    valid_application_claim_ids = {
                        claim_id
                        for claim_id in discovery_claim_ids
                        if claim_id in complete_claim_ids
                        and (required_topics is None or claim_topics.get(claim_id) in required_topics)
                    }
                    valid_discovery_claim_ids_by_application[identifier] = valid_application_claim_ids
                    applicable_scope_ids = {
                        scope_id
                        for claim_id in discovery_claim_ids
                        for scope_id in claim_scope_ids.get(claim_id, set())
                        if place_id in discovery_audit["scopes"].get(scope_id, {}).get("place_ids", [])
                    }
                    if not applicable_scope_ids:
                        report.error(
                            f"{location}.discovery_claim_ids",
                            "claim 的调研范围必须包含研究应用所落的严格调研 POI",
                        )
                    for claim_id in discovery_claim_ids:
                        for scope_id in claim_scope_ids.get(claim_id, set()) & applicable_scope_ids:
                            discovery_applications_by_scope.setdefault(scope_id, []).append(application)
                            if claim_id in valid_application_claim_ids:
                                applied_complete_claim_ids_by_scope.setdefault(scope_id, set()).add(
                                    claim_id
                                )
                    if applicable_scope_ids:
                        linked_recalled_identities.add(evidence_identity)
                        applied_complete_claim_ids.update(valid_application_claim_ids)
                        linked_claim_ids.update(valid_application_claim_ids)

    for claim_id in discovery_audit["aggregate_corroborated_claim_ids"]:
        if claim_id not in linked_claim_ids:
            session_id = discovery_audit["claim_session_ids"].get(claim_id, "unknown")
            report.error(
                f"research.discovery_assistant.sessions[{session_id}].answer_claims[{claim_id}].corroborating_note_ids",
                "聚合回答 claim 必须通过同一后续 Redbook 原帖、同 topic、scope 内 POI 和 research application 闭合",
            )

    exception_rows = _require_list(research.get("image_exceptions"), "research.image_exceptions", report)
    image_exceptions = _index_unique(exception_rows, "research.image_exceptions", report)
    exception_by_place: dict[str, dict[str, Any]] = {}
    for identifier, exception in image_exceptions.items():
        location = f"research.image_exceptions[{identifier}]"
        place_id = exception.get("place_id")
        if place_id not in places:
            report.error(f"{location}.place_id", f"地点引用不存在: {place_id}")
        elif place_id in exception_by_place:
            report.error(f"{location}.place_id", "同一地点只记录一个图片例外")
        else:
            exception_by_place[place_id] = exception
        if not _nonempty(exception.get("reason")):
            report.error(f"{location}.reason", "必须记录缺图原因")
        checked_urls = _require_list(exception.get("checked_source_urls"), f"{location}.checked_source_urls", report)
        if not checked_urls or not all(_nonempty(url) and URL_RE.match(url) for url in checked_urls):
            report.error(f"{location}.checked_source_urls", "必须记录至少一个已检查的 HTTP(S) 来源")

    xhs_rows = [
        item
        for item in evidence.values()
        if item.get("source_type") == "ugc" and item.get("channel") == "xiaohongshu"
    ]
    read_note_urls = {
        _canonical_url(item.get("url"))
        for item in xhs_rows
        if item.get("page_type") == "note" and item.get("body_read") is True and _nonempty(item.get("url"))
    }
    qualifying_note_urls = {
        _canonical_url(item.get("url"))
        for item in xhs_rows
        if _qualifying_xhs_note(item) and _nonempty(item.get("url"))
    }
    promotional_urls = {
        _canonical_url(item.get("url"))
        for item in xhs_rows
        if _nonempty(item.get("url"))
        and (item.get("content_nature") == "promotional" or item.get("ugc_status") == "promotional")
    }
    promotional = [
        item
        for item in xhs_rows
        if item.get("content_nature") == "promotional" or item.get("ugc_status") == "promotional"
    ]

    strict_places = {
        identifier: item
        for identifier, item in places.items()
        if _planning_role(packet, identifier, item) in STRICT_RESEARCH_ROLES
        and item.get("research_tier") != "transport_only"
    }
    recommended_places = {
        identifier: item
        for identifier, item in places.items()
        if packet.get("schema_version") == "6.2"
        and _planning_role(packet, identifier, item) == "recommended"
        and item.get("research_tier") != "transport_only"
    }
    covered_places = 0
    imaged_places = 0
    for place_id, place in strict_places.items():
        location = f"places_database.records[{place_id}]"
        qualifying_ids = {
            application.get("evidence_id")
            for application in applications_by_place.get(place_id, [])
            if application.get("evidence_id") in evidence
            and _qualifying_xhs_note(evidence[application["evidence_id"]])
        }
        if packet.get("schema_version") == "6.2":
            independent_groups = {
                str(evidence[evidence_id].get("independence_group") or "").strip()
                for evidence_id in qualifying_ids
                if _nonempty(evidence[evidence_id].get("independence_group"))
            }
        else:
            independent_groups = {
                str(evidence[evidence_id].get("publisher") or "").strip().casefold()
                for evidence_id in qualifying_ids
                if _nonempty(evidence[evidence_id].get("publisher"))
            }
        independent_note_urls = {
            _canonical_url(evidence[evidence_id].get("url"))
            for evidence_id in qualifying_ids
            if _nonempty(evidence[evidence_id].get("url"))
        }
        required_notes = 2 if place.get("research_tier") == "core" else 1
        if status == "complete" and len(independent_note_urls) < required_notes:
            report.error(
                f"{location}.research_tier",
                f"{place.get('research_tier')} 地点至少需要 {required_notes} 篇合格的小红书单篇笔记",
            )
        if status == "complete" and len(independent_groups) < required_notes:
            report.error(
                f"{location}.evidence_ids",
                f"{place.get('research_tier')} 地点至少需要 {required_notes} 个独立亲历组",
            )
        if (
            qualifying_ids
            and len(independent_note_urls) >= required_notes
            and len(independent_groups) >= required_notes
        ):
            covered_places += 1
        has_authentic_image = place_id in authentic_image_place_ids
        if has_authentic_image:
            imaged_places += 1
            if status == "complete" and place_id in exception_by_place:
                report.error(f"research.image_exceptions[{place_id}]", "已有图片的地点无需记录缺图例外")
        else:
            if status == "complete" and place_id not in exception_by_place:
                report.error(f"{location}.images", "空图片必须记录结构化例外；存在候选但无真实 POI 图片时同样记录已检查来源")
            if status == "complete" and place.get("research_tier") == "core":
                report.error(f"{location}.images", "core 地点必须配置至少一张已验证真实关联的可发布图片")

    for place_id, place in recommended_places.items():
        location = f"places_database.records[{place_id}]"
        credible_ids = {
            evidence_id
            for evidence_id in place.get("evidence_ids", [])
            if evidence_id in evidence
            and evidence[evidence_id].get("source_type")
            in {"official", "ugc", "commercial_inventory", "ranking"}
        }
        if status == "complete" and not credible_ids:
            report.error(
                f"{location}.evidence_ids",
                "recommended 地点至少保留一条可追溯的官方、UGC 或库存证据",
            )
        qualifying_ids = {
            application.get("evidence_id")
            for application in applications_by_place.get(place_id, [])
            if application.get("evidence_id") in evidence
            and _qualifying_xhs_note(evidence[application["evidence_id"]])
        }
        if status == "complete" and place.get("subjective_claims") is True and not qualifying_ids:
            report.error(
                f"{location}.subjective_claims",
                "带主观体验结论的 recommended 地点至少需一篇合格 UGC",
            )

    for place_id in exception_by_place:
        if status == "complete" and place_id not in strict_places:
            report.error(f"research.image_exceptions[{place_id}].place_id", "图片例外只记录 scheduled / fallback 的 core / standard 地点")

    strict_count = len(strict_places)
    place_coverage = round(covered_places * 100 / strict_count, 1) if strict_count else 100.0
    image_coverage = round(imaged_places * 100 / strict_count, 1) if strict_count else 100.0
    if status == "complete" and strict_count and covered_places != strict_count:
        report.error("research.applications", "所有 scheduled / fallback 的非纯交通 POI 都必须通过 UGC 调研门禁")
    if status == "complete" and strict_count and image_coverage < 80:
        report.error("places_database.records.images", "scheduled / fallback 地点的真实图片覆盖率必须达到 80%")
    if status == "complete" and assistant_status == "complete":
        for scope_id, scope in discovery_audit["scopes"].items():
            applied_claim_ids = applied_complete_claim_ids_by_scope.get(scope_id, set())
            if scope.get("kind") == "destination_city":
                has_key_discovery_chain = any(
                    claim_dimensions.get(claim_id) == "destination_landscape"
                    for claim_id in applied_claim_ids
                )
            else:
                has_key_discovery_chain = bool(discovery_applications_by_scope.get(scope_id))
            if not has_key_discovery_chain:
                report.error(
                    f"research.discovery_assistant.scopes[{scope_id}]",
                    "每个目的地至少有一条点点 destination_landscape claim，通过直接召回或后续 Redbook 佐证原帖落到 scope 内 POI",
                )
        if not any(
            claim_dimensions.get(claim_id) == "route_timing"
            for claim_id in applied_complete_claim_ids
        ):
            report.error(
                "research.applications",
                "route_timing 需要至少一条 complete claim，通过直接召回或后续 Redbook 佐证原帖形成有效 research application",
            )

    if status == "complete":
        lodging_required = bool(
            isinstance(packet.get("intake"), dict)
            and packet["intake"].get("lodging_required") is True
        )
        transport_mode = str(
            packet.get("trip", {}).get("transport_mode") or ""
            if isinstance(packet.get("trip"), dict)
            else ""
        )
        self_drive = bool(re.search(r"自驾|驾车|租车", transport_mode))
        for scope_id, scope in discovery_audit["scopes"].items():
            if scope.get("kind") != "destination_city":
                continue
            required_topics = {"overview", "food"}
            if lodging_required:
                required_topics.add("lodging")
            if self_drive:
                required_topics.add("parking")
            missing_topics = sorted(
                required_topics - research_topics_by_scope.get(scope_id, set())
            )
            if missing_topics:
                report.error(
                    "research.applications",
                    "每个 destination_city 的必需 topic 由合格小红书原帖 evidence 与 scope 内 POI application 完成，点点只承担前置发现；"
                    + f"scope={scope_id}；当前待补充: "
                    + ", ".join(missing_topics),
                )

    destination_city_ids = set(
        packet.get("trip", {}).get("destination_city_ids", [])
        if isinstance(packet.get("trip"), dict)
        else []
    )
    scope_city_ids = discovery_audit["scope_city_ids"]
    cross_destination_route_decision_found = False
    for decision_id, decision in decisions.items():
        decision_evidence_ids = set(decision.get("evidence_ids", []))
        decision_places = set(decision.get("place_ids", []))
        for evidence_id in decision_evidence_ids:
            item = evidence.get(evidence_id, {})
            if (
                item.get("source_type") == "ugc"
                and item.get("channel") == "xiaohongshu"
                and not _qualifying_xhs_note(item)
            ):
                report.error(
                    f"decisions[{decision_id}].evidence_ids",
                    "收藏板、搜索页、主页和推广内容只承担地点发现，不支撑决策",
                )
        decision_claim_ids = _require_list(
            decision.get("discovery_claim_ids", []),
            f"decisions[{decision_id}].discovery_claim_ids",
            report,
        )
        if len(decision_claim_ids) != len(set(decision_claim_ids)):
            report.error(f"decisions[{decision_id}].discovery_claim_ids", "点点 claim 引用应去重")
        _refs(
            decision_claim_ids,
            discovery_claims,
            f"decisions[{decision_id}].discovery_claim_ids",
            report,
        )
        valid_decision_claim_ids: set[str] = set()
        for claim_id in decision_claim_ids:
            has_claim_chain = any(
                claim_id in valid_discovery_claim_ids_by_application.get(application_id, set())
                and application.get("place_id") in decision_places
                and application.get("evidence_id") in decision_evidence_ids
                for application_id, application in applications.items()
            )
            if not has_claim_chain:
                report.error(
                    f"decisions[{decision_id}].discovery_claim_ids",
                    "决策引用的点点 claim 必须回溯到相同原帖证据、关联地点与研究应用",
                )
            else:
                valid_decision_claim_ids.add(claim_id)
        if decision.get("category") in {"route", "transport", "timing"}:
            route_claim_city_ids = {
                city_id
                for claim_id in valid_decision_claim_ids & complete_claim_ids
                if claim_dimensions.get(claim_id) == "route_timing"
                for scope_id in claim_scope_ids.get(claim_id, set())
                for city_id in scope_city_ids.get(scope_id, set())
            }
            cross_destination_route_decision_found = (
                cross_destination_route_decision_found
                or bool(destination_city_ids)
                and destination_city_ids <= route_claim_city_ids
            )
        if decision.get("experience_based") is not True:
            continue
        has_intersection = any(
            application.get("place_id") in decision_places
            and application.get("evidence_id") in decision_evidence_ids
            and application.get("evidence_id") in evidence
            and _qualifying_xhs_note(evidence[application["evidence_id"]])
            for application in applications.values()
        )
        if not has_intersection:
            report.error(
                f"decisions[{decision_id}].evidence_ids",
                "体验型决策必须引用与关联地点相交的合格小红书笔记",
            )

    if (
        status == "complete"
        and assistant_status == "complete"
        and len(destination_city_ids) > 1
        and not cross_destination_route_decision_found
    ):
        report.error(
            "decisions",
            "多目的地行程需要一个路线/交通/时段决策；其 complete route_timing claim 的 scope.city_ids 并集覆盖全部 trip.destination_city_ids，并串联召回原帖与研究应用",
        )

    discovery_metrics = report.metrics.get("xiaohongshu_discovery_assistant")
    if isinstance(discovery_metrics, dict):
        discovery_metrics["linked_recalled_note_count"] = len(linked_recalled_identities)
        discovery_metrics["linked_claim_count"] = len(linked_claim_ids)

    report.metrics["xiaohongshu_research"] = {
        "read_single_note_count": len(read_note_urls),
        "qualified_note_count": len(qualifying_note_urls),
        "promotional_excluded_count": len(promotional_urls) if promotional_urls else len(promotional),
        "selected_poi_count": strict_count,
        "selected_poi_covered_count": covered_places,
        "selected_poi_coverage_pct": place_coverage,
        "selected_poi_image_count": imaged_places,
        "selected_poi_image_coverage_pct": image_coverage,
        "retained_poi_count": len(places),
        "scheduled_or_fallback_poi_count": strict_count,
        "recommended_poi_count": len(recommended_places),
    }


def _validate_preference_exceptions(
    packet: dict[str, Any], places: dict[str, dict[str, Any]], decisions: dict[str, dict[str, Any]], report: Report
) -> None:
    profile = packet.get("profile", {})
    preferences = profile.get("resolved_preferences", {}) if isinstance(profile, dict) else {}
    lodging_pref = preferences.get("lodging", {}) if isinstance(preferences, dict) else {}
    preferred_groups = lodging_pref.get("preferred_groups", []) if isinstance(lodging_pref, dict) else []
    if not preferred_groups:
        return
    selected_refs = {
        day.get("sidebar", {}).get("lodging", {}).get("place_ref")
        for day in packet.get("days", [])
        if isinstance(day, dict) and day.get("sidebar", {}).get("lodging", {}).get("status") == "hotel"
    }
    for ref in selected_refs:
        place = places.get(ref, {})
        brand_group = place.get("brand_group")
        if brand_group and brand_group not in preferred_groups:
            exceptions = [
                decision
                for decision in decisions.values()
                if decision.get("category") == "lodging"
                and decision.get("exception_code") in {"no_preferred_group", "route_inconvenient"}
                and _nonempty(decision.get("reason"))
            ]
            if not exceptions:
                report.error(f"places_database.records[{ref}].brand_group", "选择非优先集团酒店时必须记录可审计例外与理由")
        elif not brand_group:
            report.warn(f"places_database.records[{ref}].brand_group", "已配置优先酒店集团，建议记录品牌集团以验证偏好例外")


def _validate_planning_role_relationships(
    packet: dict[str, Any], places: dict[str, dict[str, Any]], report: Report
) -> None:
    if packet.get("schema_version") != "6.2":
        return
    scheduled_refs, fallback_refs = _place_refs_by_role(packet)
    fallback_only_refs = fallback_refs - scheduled_refs
    for place_id, place in places.items():
        location = f"places_database.records[{place_id}].planning_role"
        role = _planning_role(packet, place_id, place)
        if role == "scheduled" and place_id not in scheduled_refs:
            report.error(location, "scheduled 地点必须出现在时间线或右栏主方案")
        elif role == "fallback" and place_id not in fallback_only_refs:
            report.error(location, "fallback 地点必须由右栏或决策的结构化 place_ref 引用")
        elif role == "recommended" and place_id in scheduled_refs | fallback_refs:
            report.error(location, "被排程或用作备选的地点应分别标记 scheduled 或 fallback")


def _validate_expenses(
    packet: dict[str, Any], inventory_results: dict[str, dict[str, Any]], report: Report
) -> None:
    database = _require_object(packet.get("expenses_database"), "expenses_database", report)
    if not _nonempty(database.get("currency")):
        report.error("expenses_database.currency", "必须单独记录币种")
    rows = _require_list(database.get("records"), "expenses_database.records", report)
    index = _index_unique(rows, "expenses_database.records", report)
    for identifier, item in index.items():
        location = f"expenses_database.records[{identifier}]"
        for field_name in ("item", "category", "status"):
            if not _nonempty(item.get(field_name)):
                report.error(f"{location}.{field_name}", "必填")
        for field_name in ("estimated_amount", "actual_amount"):
            value = item.get(field_name)
            if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool)):
                report.error(f"{location}.{field_name}", "必须是数值或 null")
            if isinstance(value, (int, float)) and value < 0:
                report.error(f"{location}.{field_name}", "金额不得为负数")
        if item.get("status") not in ALLOWED_EXPENSE_STATUS:
            report.error(f"{location}.status", "只能是待办或已完成")
        if item.get("status") == "已完成" and item.get("actual_amount") is None:
            report.error(f"{location}.actual_amount", "已完成项必须填写实际支出")
        binding_fields = ("booking_url", "inventory_result_ref", "product_ref", "product_name")
        missing_binding_fields = [field_name for field_name in binding_fields if field_name not in item]
        if missing_binding_fields:
            report.error(
                location,
                "每条支出固定保留 booking_url、inventory_result_ref、product_ref 与 product_name，无匹配时均为 null",
            )
        booking_url = item.get("booking_url")
        inventory_ref = item.get("inventory_result_ref")
        if booking_url is None and inventory_ref is not None:
            report.error(f"{location}.inventory_result_ref", "空预订链接对应 null 库存引用")
        elif booking_url is None and (
            item.get("product_ref") is not None or item.get("product_name") is not None
        ):
            report.error(
                location,
                "无 FlyAI 匹配结果时 booking_url、inventory_result_ref、product_ref 与 product_name 均为 null",
            )
        elif booking_url is not None:
            if not _nonempty(booking_url) or not URL_RE.match(booking_url):
                report.error(f"{location}.booking_url", "预订链接必须是 HTTP(S) URL 或 null")
            result = inventory_results.get(inventory_ref)
            if result is None:
                report.error(f"{location}.inventory_result_ref", "预订链接必须引用 FlyAI 成功查询的结果")
            else:
                if result.get("status") != "bookable":
                    report.error(f"{location}.inventory_result_ref", "支出只绑定 bookable 库存结果")
                if booking_url != result.get("booking_url"):
                    report.error(f"{location}.booking_url", "保留 FlyAI 返回的完整原始跳转链接")
                product_ref = item.get("product_ref")
                if not _nonempty(product_ref) or product_ref != result.get("stable_id"):
                    report.error(f"{location}.product_ref", "可预订支出使用 product_ref 精确匹配库存 stable_id")
                product_name = str(item.get("product_name") or "").strip()
                if not product_name or product_name != str(result.get("name") or "").strip():
                    report.error(f"{location}.product_name", "可预订支出使用 product_name 精确匹配库存商品名")
                if product_name not in str(item.get("item") or ""):
                    report.error(f"{location}.item", "消费项目必须包含所绑定库存商品名")
                inventory_amount = result.get("price", {}).get("amount") if isinstance(result.get("price"), dict) else None
                if item.get("estimated_amount") is None and inventory_amount is not None:
                    report.error(f"{location}.estimated_amount", "FlyAI 已返回可解析价格时用于预估支出")
        creator = _require_object(item.get("creator"), f"{location}.creator", report)
        if creator.get("kind") == "current_user":
            pass
        elif creator.get("kind") == "named_user" and _nonempty(creator.get("name")):
            pass
        else:
            report.error(f"{location}.creator", "必须是当前用户或明确命名用户")


def validate_packet(
    packet: dict[str, Any],
    *,
    packet_path: Path | None = None,
    fixture_mode: bool = False,
) -> Report:
    report = Report()
    context = ValidationContext(
        packet_dir=Path(packet_path).resolve().parent if packet_path is not None else None,
        fixture_mode=fixture_mode,
    )
    for field_name in TOP_LEVEL_FIELDS:
        if field_name not in packet:
            report.error(field_name, "缺少顶层字段")
    if packet.get("schema_version") not in SUPPORTED_PACKET_VERSIONS:
        report.error("schema_version", "必须是 6.0、6.1 或 6.2")
    if not _nonempty(packet.get("title")):
        report.error("title", "必须在规划完成后生成诗意标题")
    else:
        title = packet["title"].strip()
        if title.count("｜") != 1 or "|" in title:
            report.error("title", "必须使用且仅使用一个全角｜组成“文化/地理锚点｜本次旅程画面”")
        else:
            first, second = (part.strip() for part in title.split("｜", 1))
            if len(first) < 4 or len(second) < 4:
                report.error("title", "双句都必须是有完整语义的短句")
            if len(first) > 14 or len(second) > 14:
                report.warn("title", "单句通常保持 6–10 个汉字；请人工复核节奏")
        if TITLE_MARKETING_RE.search(title) or TITLE_METADATA_RE.search(title):
            report.error("title", "不得使用空洞旅游营销语、行程天数或旅行方式代替诗意标题")
    _parse_date(packet.get("sources_checked_at"), "sources_checked_at", report)
    _validate_profile(packet, report)
    _validate_workflow(packet, report)
    _validate_update_control(packet, report)
    cities = _validate_cities(packet, report)
    _validate_trip_structure(packet, cities, report)
    inventory_audit = _validate_travel_inventory(packet, report)
    evidence = _validate_evidence(packet, context, report)
    places, authentic_image_place_ids = _validate_places(
        packet,
        evidence,
        cities,
        inventory_audit["results"],
        context,
        report,
    )
    days, events = _validate_days(packet, places, cities, evidence, report)
    decisions = _validate_decisions(packet, days, events, evidence, places, cities, report)
    _validate_planning_role_relationships(packet, places, report)
    _validate_research(
        packet,
        evidence,
        places,
        authentic_image_place_ids,
        cities,
        decisions,
        context,
        report,
    )
    _validate_preference_exceptions(packet, places, decisions, report)
    _validate_expenses(packet, inventory_audit["results"], report)
    validate_details(packet, report)
    validate_constraints(packet, report)
    validate_route_maps(packet, report, context.packet_dir)
    validate_reader_copy(packet, report)
    checklist = _require_object(packet.get("checklist"), "checklist", report)
    for key in ("important", "electronics", "daily", "clothing", "medical", "cosmetics", "bring", "take_home"):
        _require_list(checklist.get(key), f"checklist.{key}", report)
    raw = json.dumps(packet, ensure_ascii=False)
    if PLACEHOLDER_RE.search(raw):
        report.error("work-packet", "包含未解析占位符")
    return report


def _extract_marked(text: str, start: str, end: str) -> list[str]:
    pattern = re.compile(re.escape(start) + r"(.*?)" + re.escape(end), re.S)
    return [match.group(1) for match in pattern.finditer(text)]


def _heading_sections(text: str) -> list[str]:
    headings: list[str] = []
    pattern = re.compile(r"^(?:\t*##\s+(.+?)\s*|<h2(?:\s[^>]*)?>(.*?)</h2>)$", re.M)
    for match in pattern.finditer(text):
        headings.append((match.group(1) or match.group(2) or "").strip())
    return headings


def _validate_plain_sidebar(value: str, location: str, report: Report) -> None:
    if re.search(r"\*\*(?:天气|入住|就餐)\*\*|<strong>(?:天气|入住|就餐)</strong>", value):
        report.error(location, "右栏使用天气首行、入住段落和适用餐次直接表达")
    meal_labels = re.findall(r"(早餐|午餐|晚餐)：", value)
    meal_order = {"早餐": 10, "午餐": 20, "晚餐": 30}
    if meal_labels != sorted(set(meal_labels), key=meal_order.get):
        report.error(location, "适用餐次需要按早餐 → 午餐 → 晚餐排列且每类一行")


def _notion_itinerary_columns(text: str) -> list[tuple[str, str]]:
    itinerary = text.split("## 行程规划", 1)[-1].split('<callout icon="💡" color="yellow_bg">', 1)[0]
    pattern = re.compile(
        r'<columns>\s*'
        r'<column ratio="70">\s*(.*?)\s*</column>\s*'
        r'<column ratio="30">\s*(.*?)\s*</column>\s*'
        r'</columns>',
        re.S,
    )
    return pattern.findall(itinerary)


def _validate_common_document(text: str, platform: str, report: Report) -> None:
    if PLACEHOLDER_RE.search(text):
        report.error("document", "包含未解析占位符")
    if platform in {"local", "notion"}:
        sections = _heading_sections(text)
        if sections != SECTION_ORDER:
            report.error("document.sections", f"二级章节必须且仅能是 {' → '.join(SECTION_ORDER)}")
    if platform == "local":
        timelines = re.findall(r"<!-- TIMELINE_START:[^>]+ -->(.*?)<!-- TIMELINE_END:[^>]+ -->", text, re.S)
        sidebars = re.findall(r"<!-- SIDEBAR_START:[^>]+ -->(.*?)<!-- SIDEBAR_END:[^>]+ -->", text, re.S)
        if not timelines or len(timelines) != len(sidebars):
            report.error("document.day_cards", "每日必须有对应的左右栏边界")
        for position, value in enumerate(timelines):
            if TIMELINE_FORBIDDEN.search(value):
                report.error(f"document.timeline[{position}]", "左栏出现决策理由或 Plan B")
        for position, value in enumerate(sidebars):
            if SIDEBAR_FORBIDDEN.search(value):
                report.error(f"document.sidebar[{position}]", "右栏出现决策理由、取舍或 Plan B")
            _validate_plain_sidebar(value, f"document.sidebar[{position}]", report)
    elif platform == "notion":
        columns = _notion_itinerary_columns(text)
        if not columns:
            report.error("document.day_cards", "每日需要有对应的左右栏内容")
        for position, (timeline, sidebar) in enumerate(columns):
            if TIMELINE_FORBIDDEN.search(timeline):
                report.error(f"document.timeline[{position}]", "左栏出现决策理由或 Plan B")
            if SIDEBAR_FORBIDDEN.search(sidebar):
                report.error(f"document.sidebar[{position}]", "右栏出现决策理由、取舍或 Plan B")
            _validate_plain_sidebar(sidebar, f"document.sidebar[{position}]", report)
    if platform != "notion" and "TRAVEL_SEMANTIC_SHA256:" not in text and "travel-semantic-sha256" not in text:
        report.error("document.semantic_hash", "缺少跨平台语义指纹")


def _validate_feishu_document(text: str, report: Report) -> None:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        report.error("document.xml", f"XML 不合法: {exc}")
        return
    if root.tag != "doc":
        report.error("document.xml", "根元素必须是 doc")
    level_two = [element.text or "" for element in root.findall(".//heading") if element.get("level") == "2"]
    if level_two != SECTION_ORDER:
        report.error("document.sections", f"二级章节必须且仅能是 {' → '.join(SECTION_ORDER)}")
    day_grids = [grid for grid in root.findall("grid") if grid.get("data-day")]
    if not day_grids:
        report.error("document.day_cards", "缺少每日双栏")
    for position, grid in enumerate(day_grids):
        if grid.get("columns") != "7,3":
            report.error(f"document.day_cards[{position}]", "必须是 70/30 双栏")
        columns = grid.findall("column")
        if len(columns) != 2 or [column.get("data-zone") for column in columns] != ["timeline", "sidebar"]:
            report.error(f"document.day_cards[{position}]", "必须依次包含 timeline 与 sidebar")
            continue
        timeline_text = "".join(columns[0].itertext())
        sidebar_text = "".join(columns[1].itertext())
        if TIMELINE_FORBIDDEN.search(timeline_text):
            report.error(f"document.timeline[{position}]", "左栏出现决策理由或 Plan B")
        if SIDEBAR_FORBIDDEN.search(sidebar_text):
            report.error(f"document.sidebar[{position}]", "右栏出现决策理由、取舍或 Plan B")
        timeline_children = list(columns[0])
        sidebar_children = list(columns[1])
        date_heading = timeline_children[0] if timeline_children else None
        weather_heading = sidebar_children[0] if sidebar_children else None
        if (
            date_heading is None
            or date_heading.tag != "heading"
            or date_heading.get("level") != "3"
            or date_heading.get("background-color") != "light-yellow"
            or not re.fullmatch(r"\d{2}\.\d{2}", date_heading.text or "")
        ):
            report.error(f"document.day_cards[{position}].date", "左栏首块需要是浅黄色 MM.DD")
        if (
            weather_heading is None
            or weather_heading.tag != "heading"
            or weather_heading.get("level") != "3"
            or weather_heading.get("background-color") != "light-blue"
            or not (weather_heading.text or "").strip()
        ):
            report.error(f"document.day_cards[{position}].weather", "右栏首块需要是浅蓝色天气或城市链")
        headings = columns[1].findall("heading")
        if len(headings) != 1:
            report.error(f"document.sidebar[{position}]", "右栏保留天气首行一个标题块")
        paragraphs = columns[1].findall("paragraph")
        paragraph_text = "\n".join(element.text or "" for element in paragraphs)
        _validate_plain_sidebar(paragraph_text, f"document.sidebar[{position}]", report)

    tips = root.find("./callout[@background-color='light-yellow']")
    if tips is None or tips.find("heading[@level='2']") is None or tips.find("heading[@level='2']").text != "Tips":
        report.error("document.tips", "Tips 标题和全部内容需要位于同一浅黄色 callout")

    checklist_rows = root.findall("./grid[@data-checklist-row]")
    if [len(row.findall("column")) for row in checklist_rows] != [3, 3, 2]:
        report.error("document.checklist", "check List 需要使用三行 3+3+2 分栏")
    elif any(column.find("checkbox") is None for row in checklist_rows for column in row.findall("column")):
        report.error("document.checklist", "check List 每个分组需要使用原生 checkbox")
    if root.findall(".//table"):
        report.error("document.database", "飞书文档不得为 Base 再维护普通表格副本")
    place_resource = root.find(".//*[@data-resource='place-base-view']")
    if place_resource is None:
        place_resource = root.find(".//*[@data-publish-marker='FEISHU_PLACE_BASE_VIEW']")
    expense_resource = root.find(".//*[@data-resource='expense-base-view']")
    if expense_resource is None:
        expense_resource = root.find(".//*[@data-publish-marker='FEISHU_EXPENSE_BASE_VIEW']")
    if place_resource is None or expense_resource is None:
        report.error("document.database", "必须保留 Base 地点画廊与支出表格的链接/发布锚点")


def _validate_local_layout(text: str, report: Report) -> None:
    cards = re.findall(r"<!-- DAY_CARD_START:[^>]+ -->(.*?)<!-- DAY_CARD_END:[^>]+ -->", text, re.S)
    if not cards:
        report.error("document.day_cards", "Markdown 每日需要使用 HTML 70/30 双栏卡片")
    header_pattern = re.compile(
        r'<table class="travel-day-card"[^>]*>\s*'
        r'<colgroup><col style="width:70%;"><col style="width:30%;"></colgroup>\s*'
        r'<tr>\s*'
        r'<th[^>]*background-color:#FFF4CC[^>]*>\d{2}\.\d{2}</th>\s*'
        r'<th[^>]*background-color:#E8F3FF[^>]*>[^<]+</th>',
        re.S,
    )
    for position, card in enumerate(cards):
        if not header_pattern.search(card):
            report.error(
                f"document.day_cards[{position}]",
                "Markdown 卡片需要在双栏首行对齐浅黄色 MM.DD 和浅蓝色天气或城市链",
            )

    tips_pattern = re.compile(
        r'<section class="travel-tips"[^>]*background-color:#FFF4CC[^>]*>\s*'
        r'<h2>Tips</h2>.*?<h3>信息核验</h3>.*?</section>',
        re.S,
    )
    if not tips_pattern.search(text):
        report.error("document.tips", "Tips 标题和全部内容需要位于同一浅黄色 section")

    checklist_section = text.split("## check List", 1)[-1].split("## 支出", 1)[0]
    if re.findall(r'data-columns="(\d+)"', checklist_section) != ["3", "3", "2"]:
        report.error("document.checklist", "check List 需要使用三行 3+3+2 分栏")
    if '<input type="checkbox"' not in checklist_section:
        report.error("document.checklist", "check List 需要使用 checkbox")


def _validate_notion_layout(text: str, report: Report) -> None:
    if re.search(r"<!--[\s\S]*?-->", text):
        report.error("document.internal_markers", "Notion 正文使用面向读者的原生内容块")
    cards = _notion_itinerary_columns(text)
    if not cards:
        report.error("document.day_cards", "Notion 每日需要使用 70/30 columns")
    for position, (timeline, sidebar) in enumerate(cards):
        if not re.match(r'###\s+\d{2}\.\d{2}\s+\{color="yellow_bg"\}', timeline):
            report.error(f"document.day_cards[{position}].date", "左栏首块需要是浅黄色 MM.DD")
        weather_match = re.match(r'###\s+(.+?)\s+\{color="blue_bg"\}', sidebar)
        if weather_match is None or not weather_match.group(1).strip():
            report.error(f"document.day_cards[{position}].weather", "右栏首块需要是浅蓝色天气或城市链")

    tips_pattern = re.compile(
        r'<callout icon="💡" color="yellow_bg">\s*## Tips.*?### 信息核验.*?</callout>',
        re.S,
    )
    if not tips_pattern.search(text):
        report.error("document.tips", "Tips 标题和全部内容需要位于同一浅黄色 callout")

    checklist_section = text.split("## check List", 1)[-1].split("## 支出", 1)[0]
    checklist_rows = re.findall(r"<columns>(.*?)</columns>", checklist_section, re.S)
    if [row.count("<column ratio=") for row in checklist_rows] != [3, 3, 2]:
        report.error("document.checklist", "check List 需要使用三行 3+3+2 分栏")
    if not re.search(r"- \[[ xX]\]", checklist_section):
        report.error("document.checklist", "check List 需要使用原生 checkbox")


def validate_document(text: str, platform: str, packet: dict[str, Any] | None = None) -> Report:
    report = Report()
    _validate_common_document(text, platform, report)
    validate_visible_copy(text, report)
    if platform == "local":
        _validate_local_layout(text, report)
        if "<!-- PLACE_DATABASE_LOCAL -->" not in text or "| 地点 |" not in text:
            report.error("document.places", "Markdown 必须把地点数据库降级为表格")
        if "<!-- EXPENSE_DATABASE_LOCAL -->" not in text or "| 项目 | 预估支出 | 实际支出 | 分类 | 创建人 | 状态 | 预订链接 |" not in text:
            report.error("document.expenses", "Markdown 必须使用七列支出表")
    elif platform == "notion":
        _validate_notion_layout(text, report)
        places_section = text.split("## 地点收集", 1)[-1].split("## check List", 1)[0]
        expenses_section = text.split("## 支出", 1)[-1]
        if re.search(r"^\|.*\|$", places_section, re.M) or re.search(r"^\|.*\|$", expenses_section, re.M):
            report.error("document.database", "Notion 不得以静态表格冒充原生数据库")
    else:
        _validate_feishu_document(text, report)
    if packet is not None:
        from render_trip_plan import render, semantic_hash

        if text.strip() != render(packet, platform).strip():
            report.error("document.content", "文档与当前工作包的渲染结果不一致，请核对修改后再生成")
        expected = semantic_hash(packet)
        if platform != "notion" and expected not in text:
            report.error("document.semantic_hash", "与工作包语义指纹不一致")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="验证旅行工作包与平台文档")
    subparsers = parser.add_subparsers(dest="command", required=True)
    packet_parser = subparsers.add_parser("packet")
    packet_parser.add_argument("path", type=Path)
    document_parser = subparsers.add_parser("document")
    document_parser.add_argument("--platform", choices=("local", "notion", "feishu"), required=True)
    document_parser.add_argument("--packet", type=Path)
    document_parser.add_argument("path", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "packet":
            with args.path.open(encoding="utf-8") as handle:
                packet = json.load(handle)
            report = validate_packet(packet, packet_path=args.path)
        else:
            text = args.path.read_text(encoding="utf-8")
            packet = None
            if args.packet:
                with args.packet.open(encoding="utf-8") as handle:
                    packet = json.load(handle)
            report = validate_document(text, args.platform, packet)
    except (OSError, json.JSONDecodeError) as exc:
        report = Report(errors=[f"读取失败: {exc}"])
    print(json.dumps(report.payload(), ensure_ascii=False, indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
