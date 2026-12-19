#!/usr/bin/env python3
"""Validate live Notion page and database snapshots against a publish bundle."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import unquote, urlparse

from materialize_image_assets import ImageAssetError, download_image, inspect_image_bytes
from notion_publish_bundle import (
    INTERNAL_MARKER_RE,
    PublishBundleError,
    load_json,
    parse_page_structure,
    sha256_json,
    split_artifact,
    validate_bundle_integrity,
    write_json_atomic,
)


FIELD_TYPES = {
    "title",
    "rich_text",
    "select",
    "multi_select",
    "number",
    "people",
    "status",
    "url",
    "files",
}
DATABASE_TAG_RE = re.compile(r"<database\b(?P<attrs>[^>]*)>", re.I)
ATTRIBUTE_RE = re.compile(
    r"(?P<name>[A-Za-z_:][\w:.-]*)\s*=\s*"
    r'(?:"(?P<double>[^"]*)"|\'(?P<single>[^\']*)\'|(?P<bare>[^\s>]+))'
)
JSON_UNWRAP_MAX_DEPTH = 5
NOTION_MEDIA_HOSTS = {
    "prod-files-secure.s3.us-west-2.amazonaws.com",
    "secure.notion-static.com",
    "file.notion.so",
}


class LiveReport:
    def __init__(self) -> None:
        self.errors: list[dict[str, str]] = []
        self.expected_structure_sha256 = ""
        self.live_structure_sha256 = ""

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, path: str, message: str) -> None:
        self.errors.append({"path": path, "message": message})

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": "pass" if self.ok else "fail",
            "errors": self.errors,
            "expected_structure_sha256": self.expected_structure_sha256,
            "live_structure_sha256": self.live_structure_sha256,
        }


def _decode_json_container(value: str) -> Any | None:
    stripped = value.strip()
    if len(stripped) < 2 or (stripped[0], stripped[-1]) not in {
        ("{", "}"),
        ("[", "]"),
        ('"', '"'),
    }:
        return None
    try:
        decoded = json.loads(stripped)
    except json.JSONDecodeError:
        return None
    if isinstance(decoded, (dict, list)):
        return decoded
    if isinstance(decoded, str) and decoded != value:
        nested = decoded.strip()
        if len(nested) >= 2 and (nested[0], nested[-1]) in {
            ("{", "}"),
            ("[", "]"),
            ('"', '"'),
        }:
            return decoded
    return None


def _walk(value: Any, json_depth: int = 0) -> Iterable[Any]:
    if isinstance(value, str):
        decoded = _decode_json_container(value) if json_depth < JSON_UNWRAP_MAX_DEPTH else None
        if decoded is not None:
            yield from _walk(decoded, json_depth + 1)
        else:
            yield value
        return
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from _walk(child, json_depth)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child, json_depth)


def _normalize_runtime_id(value: Any, scheme: str) -> str:
    normalized = str(value or "").strip()
    prefix = f"{scheme}://"
    for _ in range(3):
        if normalized.startswith("{{") and normalized.endswith("}}"):
            normalized = normalized[2:-2].strip()
            continue
        if normalized.casefold().startswith(prefix):
            normalized = normalized[len(prefix) :].strip()
            continue
        break
    compact = normalized.replace("-", "")
    if re.fullmatch(r"[0-9a-fA-F]{32}", compact):
        return compact.casefold()
    return normalized.casefold()


def _data_source_id(value: Any) -> str:
    return _normalize_runtime_id(value, "collection")


def _user_id(value: Any) -> str:
    return _normalize_runtime_id(value, "user")


def _plain_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        return "".join(_plain_text(item) for item in value)
    if isinstance(value, dict):
        for key in ("plain_text", "text", "content", "name", "title", "value"):
            if key in value:
                return _plain_text(value[key])
    return ""


def read_page_fetch(path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return normalize_page_fetch_text(raw)
    candidates = _page_text_candidates(parsed)
    if not candidates:
        raise PublishBundleError("page fetch 快照需要包含 Notion 页面文本")
    return normalize_page_fetch_text(max(candidates, key=len))


def _page_text_candidates(value: Any) -> list[str]:
    return [
        candidate
        for candidate in _walk(value)
        if isinstance(candidate, str)
        and (
            re.search(r"<page\b[^>]*>[\s\S]*?<content>", candidate) is not None
            or re.match(r"\A\ufeff?#\s+[^\r\n]+\r?\n", candidate) is not None
        )
        and ("## 行程规划" in candidate or "<columns>" in candidate)
    ]


def normalize_page_fetch_text(value: str) -> str:
    """Convert an actual Notion fetch payload into the validator's page artifact shape."""
    decoded = _decode_json_container(value)
    if decoded is not None:
        candidates = _page_text_candidates(decoded)
        if not candidates:
            raise PublishBundleError("page fetch 快照需要包含 Notion 页面文本")
        value = max(candidates, key=len)
    if re.match(r"\A\ufeff?#\s+[^\r\n]+\r?\n", value):
        return value

    page = re.search(
        r"<page\b[^>]*>.*?<properties>\s*(\{.*?\})\s*</properties>\s*"
        r"<content>\s*(.*?)\s*</content>\s*</page>",
        value,
        re.S,
    )
    if page is None:
        raise PublishBundleError("page fetch 快照需要包含页面 title properties 与 content")
    try:
        properties = json.loads(page.group(1))
    except json.JSONDecodeError as exc:
        raise PublishBundleError("page fetch 的 properties 需要是可解析 JSON") from exc
    title = str(properties.get("title") or "").strip()
    content = page.group(2).strip().replace(r"\:", ":")
    if not title or not content:
        raise PublishBundleError("page fetch 需要同时包含页面标题与正文")
    return f"# {title}\n\n{content}\n"


def _normalize_type(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "multi_selects": "multi_select",
        "multiselect": "multi_select",
        "richtext": "rich_text",
        "text": "rich_text",
        "file": "files",
        "person": "people",
    }
    return aliases.get(raw, raw)


def _property_type(value: Any) -> str:
    if isinstance(value, str):
        return _normalize_type(value)
    if isinstance(value, dict):
        explicit = _normalize_type(value.get("type") or value.get("property_type"))
        if explicit in FIELD_TYPES:
            return explicit
        for key in value:
            normalized = _normalize_type(key)
            if normalized in FIELD_TYPES:
                return normalized
    return ""


def _field_options(value: Any, field_type: str) -> list[str] | None:
    if field_type not in {"select", "multi_select"} or not isinstance(value, dict):
        return None
    raw_options = value.get("options")
    typed = value.get(field_type)
    if raw_options is None and isinstance(typed, dict):
        raw_options = typed.get("options")
    if not isinstance(raw_options, list):
        return []
    return sorted(
        str(item.get("name") if isinstance(item, dict) else item)
        for item in raw_options
        if str(item.get("name") if isinstance(item, dict) else item).strip()
    )


def _normalized_schema_field(name: str, definition: Any) -> dict[str, Any] | None:
    field_type = _property_type(definition)
    if not field_type:
        return None
    field: dict[str, Any] = {"name": name, "type": field_type}
    options = _field_options(definition, field_type)
    if options is not None:
        field["options"] = options
    return field


def _normalize_schema_container(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if isinstance(value, dict):
        for name, definition in value.items():
            field = _normalized_schema_field(str(name), definition)
            if field:
                result.append(field)
    elif isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("title") or "").strip()
            field = _normalized_schema_field(name, item)
            if name and field:
                result.append(field)
    return result


def _database_candidates(snapshot: Any) -> list[dict[str, Any]]:
    return [value for value in _walk(snapshot) if isinstance(value, dict)]


def _notion_database_text(snapshot: Any) -> str:
    candidates = [
        value
        for value in _walk(snapshot)
        if isinstance(value, str) and "<data-source-state>" in value
    ]
    return max(candidates, key=len) if candidates else ""


def _normalize_notion_database_text(value: str) -> dict[str, Any]:
    state_match = re.search(r"<data-source-state>\s*(\{.*?\})\s*</data-source-state>", value, re.S)
    if state_match is None:
        raise PublishBundleError("database fetch 快照需要包含 data-source-state")
    try:
        state = json.loads(state_match.group(1))
    except json.JSONDecodeError as exc:
        raise PublishBundleError("database fetch 的 data-source-state 需要是可解析 JSON") from exc

    title_match = re.search(r"The title of this (?:Database|Data Source) is:\s*([^\r\n]+)", value)
    title = str(state.get("name") or "").strip()
    if not title and title_match:
        title = title_match.group(1).strip()
    schema = _normalize_schema_container(state.get("schema", {}))
    state_data_source_id = _data_source_id(state.get("url"))
    views: list[dict[str, Any]] = []
    for raw in re.findall(r"<view\b[^>]*>\s*(\{.*?\})\s*</view>", value, re.S):
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            continue
        cover = item.get("cover")
        if isinstance(cover, dict):
            cover = cover.get("fileProperty") or cover.get("name") or cover.get("property")
        views.append(
            {
                "name": str(item.get("name") or "").strip(),
                "type": _normalize_type(item.get("type")),
                "inline": False,
                "cover_property": str(cover).strip() if cover else None,
                "filter": item.get("filter"),
                "data_source_id": _data_source_id(
                    item.get("dataSourceUrl")
                    or item.get("data_source_url")
                    or item.get("dataSourceId")
                    or item.get("data_source_id")
                ),
            }
        )
    return {
        "title": title,
        "database_id": state_data_source_id,
        "schema": schema,
        "views": views,
    }


def normalize_database_fetch(snapshot: Any) -> dict[str, Any]:
    notion_text = _notion_database_text(snapshot)
    if notion_text:
        return _normalize_notion_database_text(notion_text)
    candidates: list[tuple[int, dict[str, Any], list[dict[str, Any]]]] = []
    for candidate in _database_candidates(snapshot):
        schemas: list[dict[str, str]] = []
        for key in ("schema", "properties", "fields"):
            if key in candidate:
                schemas = _normalize_schema_container(candidate[key])
                if schemas:
                    break
        if schemas:
            score = len(schemas) * 10 + (5 if "views" in candidate else 0) + (2 if "title" in candidate else 0)
            candidates.append((score, candidate, schemas))
    if not candidates:
        raise PublishBundleError("database fetch 快照需要包含 schema/properties")
    _, database, schema = max(candidates, key=lambda item: item[0])

    title = _plain_text(database.get("title") or database.get("name")).strip()
    database_id = _data_source_id(
        database.get("database_id")
        or database.get("data_source_id")
        or database.get("id")
        or database.get("url")
        or ""
    )
    raw_views = database.get("views", [])
    if isinstance(raw_views, dict):
        raw_views = [dict(value, name=name) if isinstance(value, dict) else {"name": name, "type": value} for name, value in raw_views.items()]
    views: list[dict[str, Any]] = []
    for item in raw_views if isinstance(raw_views, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("title") or "").strip()
        view_type = _normalize_type(item.get("type") or item.get("view_type") or item.get("layout"))
        cover = item.get("cover_property") or item.get("cover") or item.get("card_cover")
        if isinstance(cover, dict):
            cover = cover.get("fileProperty") or cover.get("name") or cover.get("property")
        views.append(
            {
                "name": name,
                "type": view_type,
                "inline": bool(item.get("inline") if "inline" in item else item.get("is_inline", False)),
                "cover_property": str(cover).strip() if cover else None,
                "filter": item.get("filter"),
                "data_source_id": _data_source_id(
                    item.get("dataSourceUrl")
                    or item.get("data_source_url")
                    or item.get("dataSourceId")
                    or item.get("data_source_id")
                    or item.get("database_id")
                ),
            }
        )
    return {"title": title, "database_id": database_id, "schema": schema, "views": views}


def _find_query_results(snapshot: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    candidates: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []
    for value in _walk(snapshot):
        if not isinstance(value, dict):
            continue
        for key in ("results", "records", "pages", "items"):
            rows = value.get(key)
            if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                candidates.append((rows, value))
    if not candidates:
        raise PublishBundleError("database query 快照需要包含 results/records")
    return max(candidates, key=lambda item: len(item[0]))


def _fragment_text(value: Any) -> str:
    if isinstance(value, list):
        return "".join(_fragment_text(item) for item in value)
    if isinstance(value, dict):
        if "plain_text" in value:
            return str(value.get("plain_text") or "")
        text = value.get("text")
        if isinstance(text, dict) and "content" in text:
            return str(text.get("content") or "")
        if "content" in value:
            return str(value.get("content") or "")
    return str(value or "") if not isinstance(value, dict) else ""


def _is_notion_hosted_url(value: str) -> bool:
    parsed = urlparse(str(value or ""))
    host = (parsed.hostname or "").casefold()
    return parsed.scheme == "https" and (
        host in NOTION_MEDIA_HOSTS
        or host.endswith(".notionusercontent.com")
        or host.endswith(".notion-static.com")
    )


def _normalize_file_reference(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        reference = value.strip()
        if reference.casefold().startswith("file://"):
            try:
                payload = json.loads(unquote(reference[len("file://") :]))
            except (json.JSONDecodeError, UnicodeDecodeError):
                payload = None
            source = str(payload.get("source") or "").strip() if isinstance(payload, dict) else ""
            permission_record = payload.get("permissionRecord") if isinstance(payload, dict) else None
            if source and isinstance(permission_record, dict) and _is_notion_hosted_url(source):
                return {"name": "", "kind": "notion_hosted", "url": source}
        return {
            "name": "",
            "kind": "notion_hosted" if _is_notion_hosted_url(reference) else "external",
            "url": reference,
        }
    if not isinstance(value, dict):
        return {"name": "", "kind": "invalid", "url": ""}
    normalized_kind = str(value.get("kind") or "").strip()
    if normalized_kind in {"notion_hosted", "external", "invalid"}:
        return {
            "name": str(value.get("name") or "").strip(),
            "kind": normalized_kind,
            "url": str(value.get("url") or "").strip(),
        }
    external = value.get("external") if isinstance(value.get("external"), dict) else {}
    hosted = value.get("file") if isinstance(value.get("file"), dict) else {}
    explicit_type = str(value.get("type") or "").casefold()
    url = str(hosted.get("url") or external.get("url") or value.get("url") or "").strip()
    if external or explicit_type == "external":
        kind = "external"
    elif hosted or explicit_type in {"file", "file_upload"}:
        kind = "notion_hosted"
    elif _is_notion_hosted_url(url):
        kind = "notion_hosted"
    else:
        kind = "external"
    return {"name": str(value.get("name") or "").strip(), "kind": kind, "url": url}


def normalize_property_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    if "title" in value:
        return _fragment_text(value["title"])
    if "rich_text" in value:
        return _fragment_text(value["rich_text"])
    if "select" in value:
        selected = value["select"]
        return selected.get("name") if isinstance(selected, dict) else selected
    if "status" in value:
        status = value["status"]
        return status.get("name") if isinstance(status, dict) else status
    if "multi_select" in value:
        selected = value["multi_select"] or []
        return [item.get("name") if isinstance(item, dict) else item for item in selected]
    if "number" in value:
        return value["number"]
    if "url" in value:
        return value["url"]
    if "people" in value:
        people = value["people"] or []
        return [
            item.get("id") or item.get("name") or _plain_text(item)
            if isinstance(item, dict)
            else item
            for item in people
        ]
    if "files" in value:
        files = value["files"] or []
        return [_normalize_file_reference(item) for item in files]
    if "value" in value:
        return normalize_property_value(value["value"])
    return value


def _decode_sql_array(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not (stripped.startswith("[") and stripped.endswith("]")):
        return value
    try:
        decoded = json.loads(stripped)
    except json.JSONDecodeError:
        return value
    return decoded if isinstance(decoded, list) else value


def normalize_query_records(
    snapshot: Any,
    schema: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    records: list[dict[str, Any]] = []
    rows, container = _find_query_results(snapshot)
    field_types = {str(field.get("name") or ""): str(field.get("type") or "") for field in schema}
    for row in rows:
        properties = row.get("properties") if isinstance(row.get("properties"), dict) else row
        normalized: dict[str, Any] = {}
        for name, value in properties.items():
            field_name = str(name)
            property_value = normalize_property_value(value)
            if field_types.get(field_name) in {"multi_select", "people", "files"}:
                property_value = _decode_sql_array(property_value)
                if property_value is None:
                    property_value = []
                if field_types.get(field_name) == "files" and isinstance(property_value, list):
                    property_value = [_normalize_file_reference(item) for item in property_value]
            normalized[field_name] = property_value
        for field_name, field_type in field_types.items():
            if field_type in {"multi_select", "people", "files"} and normalized.get(field_name) is None:
                normalized[field_name] = []
        records.append(normalized)
    raw_source_ids = container.get("data_source_ids") or container.get("dataSourceIds") or []
    if isinstance(raw_source_ids, str):
        raw_source_ids = [raw_source_ids]
    if not isinstance(raw_source_ids, list):
        raw_source_ids = []
    normalized_source_ids: set[str] = set()
    for raw in raw_source_ids:
        normalized_source_id = _data_source_id(raw)
        if normalized_source_id:
            normalized_source_ids.add(normalized_source_id)
    source_ids = sorted(normalized_source_ids)
    return records, container.get("has_more") is False, source_ids


def normalize_self_fetch(snapshot: Any) -> str:
    user_ids: set[str] = set()
    for candidate in _walk(snapshot):
        if not isinstance(candidate, dict):
            continue
        self_value = candidate.get("self")
        if isinstance(self_value, dict):
            user = self_value.get("user")
            if isinstance(user, dict) and _user_id(user.get("id")):
                user_ids.add(_user_id(user.get("id")))
        metadata = candidate.get("metadata")
        if isinstance(metadata, dict) and metadata.get("type") == "self":
            user = candidate.get("user")
            if isinstance(user, dict) and _user_id(user.get("id")):
                user_ids.add(_user_id(user.get("id")))
    if len(user_ids) != 1:
        raise PublishBundleError("self fetch 快照需要唯一确定当前 Notion 用户 ID")
    return next(iter(user_ids))


def _section(body: str, heading: str, next_heading: str | None) -> str:
    start = re.search(rf"^\s*##\s+{re.escape(heading)}\s*$", body, re.M)
    if start is None:
        return ""
    if next_heading is None:
        return body[start.end() :]
    end = re.search(rf"^\s*##\s+{re.escape(next_heading)}\s*$", body[start.end() :], re.M)
    return body[start.end() : start.end() + end.start()] if end else body[start.end() :]


def _tag_attributes(value: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for match in ATTRIBUTE_RE.finditer(value):
        result[match.group("name").casefold()] = (
            match.group("double")
            if match.group("double") is not None
            else match.group("single")
            if match.group("single") is not None
            else match.group("bare") or ""
        )
    return result


def _inline_view_present(section_text: str, fetch: dict[str, Any]) -> bool:
    expected_data_source_id = _data_source_id(fetch.get("database_id"))
    if not expected_data_source_id:
        return False
    for match in DATABASE_TAG_RE.finditer(section_text):
        attributes = _tag_attributes(match.group("attrs"))
        if attributes.get("inline", "").casefold() != "true":
            continue
        if _data_source_id(attributes.get("data-source-url")) == expected_data_source_id:
            return True
    return False


def _compare_schema(
    key: str,
    expected: dict[str, Any],
    live: dict[str, Any],
    report: LiveReport,
) -> list[dict[str, Any]]:
    expected_map = {
        field["name"]: {
            "type": field["type"],
            **({"options": field["options"]} if "options" in field else {}),
        }
        for field in expected["schema"]
    }
    live_map = {
        field["name"]: {
            "type": field["type"],
            **({"options": field["options"]} if "options" in field else {}),
        }
        for field in live["schema"]
    }
    if expected_map != live_map:
        report.error(f"databases.{key}.schema", "字段名、类型与选项需要与发布包一致")
    return [
        {"name": name, **live_map.get(name, {"type": ""})}
        for name in expected_map
    ]


def _compare_property(
    path: str,
    field_name: str,
    expected: Any,
    actual: Any,
    current_user_id: str,
    report: LiveReport,
) -> None:
    if field_name == "创建人" and isinstance(expected, dict) and expected.get("mode") == "current_user":
        actual_user_ids = [_user_id(value) for value in actual] if isinstance(actual, list) else []
        if actual_user_ids != [current_user_id]:
            report.error(path, "创建人需要解析为当前 Notion 用户")
        return
    if isinstance(expected, list):
        if not isinstance(actual, list) or Counter(str(value) for value in actual) != Counter(str(value) for value in expected):
            report.error(path, f"{field_name} 需要与发布包一致")
        return
    if actual != expected:
        report.error(path, f"{field_name} 需要与发布包一致")


def _default_media_fetcher(url: str) -> bytes:
    data, _ = download_image(url)
    return data


def _validate_live_images(
    path: str,
    expected: Any,
    actual: Any,
    report: LiveReport,
    media_fetcher: Callable[[str], bytes],
    media_cache: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(expected, list) or not isinstance(actual, list):
        report.error(path, "图片属性需要是原生文件列表")
        return []
    expected_files = [
        {
            "name": str(item.get("name") or ""),
            "sha256": (item.get("asset") or item).get("sha256"),
            "mime_type": (item.get("asset") or item).get("mime_type"),
            "bytes": (item.get("asset") or item).get("bytes"),
            "width": (item.get("asset") or item).get("width"),
            "height": (item.get("asset") or item).get("height"),
        }
        for item in expected
        if isinstance(item, dict)
    ]
    if len(actual) != len(expected_files):
        report.error(path, "图片数量需要与发布包一致")
    verified: list[dict[str, Any]] = []
    for position, expected_file in enumerate(expected_files):
        item_path = f"{path}[{position}]"
        if position >= len(actual):
            continue
        reference = _normalize_file_reference(actual[position])
        if reference["kind"] != "notion_hosted" or (reference["url"] and not _is_notion_hosted_url(reference["url"])):
            report.error(item_path, "图片需要通过 Notion 原生上传，不接受外部 HTTP 热链")
            continue
        url = reference["url"]
        if not url:
            report.error(item_path, "Notion 原生图片回读缺少可见文件 URL")
            continue
        if reference["name"] and reference["name"] != str(expected_file.get("name") or ""):
            report.error(item_path, "Notion 图片稳定文件名需要与发布包一致")
        try:
            metadata = media_cache.get(url)
            if metadata is None:
                metadata = inspect_image_bytes(media_fetcher(url))
                media_cache[url] = metadata
        except (OSError, ImageAssetError, ValueError) as exc:
            report.error(item_path, "Notion 图片实际不可见或不是有效图片；先重新回读获取当前文件地址")
            continue
        canonical = {
            "name": str(expected_file.get("name") or ""),
            "sha256": metadata["sha256"],
            "mime_type": metadata["mime_type"],
            "bytes": metadata["bytes"],
            "width": metadata["width"],
            "height": metadata["height"],
        }
        if canonical != expected_file:
            report.error(item_path, "Notion 图片实际字节、MIME 或尺寸与发布包资产不一致")
        verified.append(canonical)
    return verified


def _validate_database(
    key: str,
    database: dict[str, Any],
    expected: dict[str, Any],
    fetch_snapshot: Any,
    query_snapshot: Any,
    inline_present: bool,
    current_user_id: str,
    report: LiveReport,
    media_fetcher: Callable[[str], bytes],
    media_cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    try:
        live_fetch = normalize_database_fetch(fetch_snapshot)
        records, pagination_complete, query_source_ids = normalize_query_records(
            query_snapshot,
            database["schema"],
        )
    except PublishBundleError as exc:
        report.error(f"databases.{key}", str(exc))
        return {
            "title": "",
            "primary_property": expected["primary_property"],
            "schema": [],
            "record_count": 0,
            "record_identities": [],
            "records": [],
            "views": [],
        }

    if live_fetch["title"] != database["title"]:
        report.error(f"databases.{key}.title", "数据库标题需要与发布包一致")
    schema = _compare_schema(key, expected, live_fetch, report)
    fetch_data_source_id = _data_source_id(live_fetch.get("database_id"))
    if query_source_ids != [fetch_data_source_id]:
        report.error(
            f"databases.{key}.data_source_binding",
            "query、schema、view 与页面引用需要指向同一 data source",
        )
    if not pagination_complete:
        report.error(f"databases.{key}.query", "query 快照需要覆盖全部分页记录")

    primary = database["primary_property"]
    identities = [str(row.get(primary) or "") for row in records]
    expected_identities = [str(record["identity"]) for record in database["records"]]
    if len(records) != len(database["records"]):
        report.error(f"databases.{key}.records", "记录数量需要与发布包一致")
    if Counter(identities) != Counter(expected_identities):
        report.error(f"databases.{key}.record_identities", "主键记录身份需要与发布包一致")

    by_identity: dict[str, dict[str, Any]] = {}
    for row in records:
        identity = str(row.get(primary) or "")
        if identity and identity not in by_identity:
            by_identity[identity] = row
    verified_images: dict[str, list[dict[str, Any]]] = {}
    for record in database["records"]:
        identity = str(record["identity"])
        live_row = by_identity.get(identity)
        if live_row is None:
            continue
        for field_name, expected_value in record["properties"].items():
            if field_name == "图片":
                verified_images[identity] = _validate_live_images(
                    f"databases.{key}.records[{identity}].{field_name}",
                    expected_value,
                    live_row.get(field_name),
                    report,
                    media_fetcher,
                    media_cache,
                )
                continue
            _compare_property(
                f"databases.{key}.records[{identity}].{field_name}",
                field_name,
                expected_value,
                live_row.get(field_name),
                current_user_id,
                report,
            )

    normalized_records: list[dict[str, Any]] = []
    expected_schema_names = [field["name"] for field in expected["schema"]]
    expected_schema_types = {field["name"]: field["type"] for field in expected["schema"]}
    for row in records:
        properties: dict[str, Any] = {}
        for field_name in expected_schema_names:
            value = row.get(field_name)
            if field_name == "创建人":
                actual_user_ids = [_user_id(item) for item in value] if isinstance(value, list) else []
                value = "current_user" if actual_user_ids == [current_user_id] else actual_user_ids
            elif field_name == "图片":
                identity = str(row.get(primary) or "")
                value = verified_images.get(identity, [])
            elif expected_schema_types.get(field_name) == "multi_select" and isinstance(value, list):
                value = sorted(str(item) for item in value)
            properties[field_name] = value
        normalized_records.append({"properties": properties})
    normalized_records.sort(key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    if normalized_records != expected.get("records", []):
        report.error(f"databases.{key}.records.properties", "可见记录内容需要与发布包一致")

    expected_view = database["views"][0]
    named_views = [
        view
        for view in live_fetch["views"]
        if view.get("name") == expected_view["name"]
    ]
    live_view = (
        named_views[0]
        if len(named_views) == 1 and named_views[0].get("type") == expected_view["type"]
        else None
    )
    if live_view is None:
        report.error(f"databases.{key}.views", "managed view 的名称与类型需要唯一匹配发布包")
        live_view = {"name": "", "type": "", "cover_property": None}
    elif _data_source_id(live_view.get("data_source_id")) != fetch_data_source_id:
        report.error(
            f"databases.{key}.data_source_binding",
            "query、schema、view 与页面引用需要指向同一 data source",
        )
    if expected_view.get("cover_property") != live_view.get("cover_property"):
        report.error(f"databases.{key}.views.cover_property", "画廊封面属性需要与发布包一致")
    if not inline_present:
        report.error(f"page.inline_views.{key}", "原生数据库视图需要位于对应章节内")

    normalized_view = {
        "name": live_view.get("name", ""),
        "type": live_view.get("type", ""),
        "inline": inline_present,
        "section": expected_view["section"],
        "cover_property": live_view.get("cover_property"),
    }
    tabs = []
    for tab in database["views"][1:]:
        found = [v for v in live_fetch["views"] if v.get("name") == tab["name"]]
        if len(found) != 1 or _data_source_id(found[0].get("data_source_id")) != fetch_data_source_id:
            report.error(f"databases.{key}.views", "找不到对应数据源的分组视图：" + tab["name"])
            continue
        tabs.append({field: found[0].get(field) for field in tab})
    return {
        "title": live_fetch["title"],
        "primary_property": primary,
        "schema": schema,
        "record_count": len(records),
        "record_identities": sorted(identities),
        "records": normalized_records,
        "views": [normalized_view, *tabs],
    }


def validate_live_snapshots(
    bundle: dict[str, Any],
    page_fetch_text: str,
    places_fetch: Any,
    places_query: Any,
    expenses_fetch: Any,
    expenses_query: Any,
    self_fetch: Any,
    media_fetcher: Callable[[str], bytes] | None = None,
) -> LiveReport:
    report = LiveReport()
    try:
        validate_bundle_integrity(bundle)
    except PublishBundleError as exc:
        report.error("bundle", str(exc))
        return report

    expected_structure = bundle["expected"]["structure"]
    resolved_media_fetcher = media_fetcher or _default_media_fetcher
    media_cache: dict[str, dict[str, Any]] = {}
    report.expected_structure_sha256 = bundle["expected"]["structure_sha256"]
    try:
        current_user_id = normalize_self_fetch(self_fetch)
    except PublishBundleError as exc:
        report.error("self", str(exc))
        current_user_id = ""
    live_page: dict[str, Any] = {}
    body = ""
    try:
        page_fetch_text = normalize_page_fetch_text(page_fetch_text)
    except PublishBundleError as exc:
        report.error("page.structure", str(exc))
        page_fetch_text = ""
    if INTERNAL_MARKER_RE.search(page_fetch_text):
        report.error("page.internal_markers", "Notion 页面需要由面向读者的内容块组成")
    try:
        title, body = split_artifact(page_fetch_text)
        live_page = parse_page_structure(title, body)
        route_files = bundle["page"].get("map_uploads", [])
        if route_files:
            itinerary = body.split("## 行程规划", 1)[1].split("<callout", 1)[0]
            urls = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", itinerary)
            _validate_live_images("page.routes", route_files, urls, report, resolved_media_fetcher, media_cache)
    except PublishBundleError as exc:
        report.error("page.structure", str(exc))
        live_page = {
            "title": "",
            "sections": [],
            "day_cards": [],
            "tips": {},
            "checklist": {},
        }

    fetches: dict[str, dict[str, Any]] = {}
    for key, snapshot in (("places", places_fetch), ("expenses", expenses_fetch)):
        try:
            fetches[key] = normalize_database_fetch(snapshot)
        except PublishBundleError:
            fetches[key] = {"database_id": ""}
    database_ids = [str(fetches[key].get("database_id") or "") for key in ("places", "expenses")]
    if any(not value for value in database_ids):
        report.error("databases.ids", "两个 database fetch 快照需要提供可追溯 ID")
    elif database_ids[0] == database_ids[1]:
        report.error("databases.ids", "地点与支出需要使用两个独立数据库")
    place_section = _section(body, "地点收集", "check List")
    expense_section = _section(body, "支出", None)
    inline_status = {
        "places": _inline_view_present(place_section, fetches["places"]),
        "expenses": _inline_view_present(expense_section, fetches["expenses"]),
    }

    live_databases = {
        "places": _validate_database(
            "places",
            bundle["databases"]["places"],
            expected_structure["databases"]["places"],
            places_fetch,
            places_query,
            inline_status["places"],
            current_user_id,
            report,
            resolved_media_fetcher,
            media_cache,
        ),
        "expenses": _validate_database(
            "expenses",
            bundle["databases"]["expenses"],
            expected_structure["databases"]["expenses"],
            expenses_fetch,
            expenses_query,
            inline_status["expenses"],
            current_user_id,
            report,
            resolved_media_fetcher,
            media_cache,
        ),
    }
    live_page["inline_views"] = [
        {"database": key, **live_databases[key]["views"][0]}
        for key in ("places", "expenses") if live_databases[key].get("views")
    ]
    live_structure = {"page": live_page, "databases": live_databases}
    report.live_structure_sha256 = sha256_json(live_structure)
    if report.live_structure_sha256 != report.expected_structure_sha256:
        report.error("structure_sha256", "线上结构哈希需要与发布包一致")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="根据确定性发布包验证 Notion 线上回读快照")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--page-fetch", type=Path, required=True)
    parser.add_argument("--places-fetch", type=Path, required=True)
    parser.add_argument("--places-query", type=Path, required=True)
    parser.add_argument("--expenses-fetch", type=Path, required=True)
    parser.add_argument("--expenses-query", type=Path, required=True)
    parser.add_argument("--self-fetch", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        bundle = load_json(args.bundle)
        if not isinstance(bundle, dict):
            raise PublishBundleError("发布包顶层需要是 JSON object")
        page_text = read_page_fetch(args.page_fetch)
        report = validate_live_snapshots(
            bundle,
            page_text,
            load_json(args.places_fetch),
            load_json(args.places_query),
            load_json(args.expenses_fetch),
            load_json(args.expenses_query),
            load_json(args.self_fetch),
        )
    except (OSError, PublishBundleError) as exc:
        failure = {
            "status": "fail",
            "errors": [{"path": "input", "message": str(exc)}],
            "expected_structure_sha256": "",
            "live_structure_sha256": "",
        }
        if args.output:
            write_json_atomic(args.output, failure)
        print(json.dumps(failure, ensure_ascii=False, sort_keys=True))
        return 1
    result = report.as_dict()
    if args.output:
        write_json_atomic(args.output, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
