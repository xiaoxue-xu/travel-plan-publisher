#!/usr/bin/env python3
"""Build a deterministic Notion publish bundle from a validated artifact."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable

from materialize_image_assets import ImageAssetError, validate_asset_contract
from render_trip_plan import ordered, planning_role_label, semantic_hash
from validate_trip_plan import validate_document, _validate_update_control, Report
from travel_details import active_fields, RATINGS, validate_details
from travel_prose import validate_reader_copy
from trip_constraints import validate_constraints
from route_maps import validate_route_maps
from revision import steps_for_update


BUNDLE_SCHEMA_VERSION = "2.0"
SECTION_ORDER = ["行程规划", "Tips", "地点收集", "check List", "支出"]
INTERNAL_MARKER_RE = re.compile(
    r"<!--|-->|DAY_CARD_(?:START|END)|TIMELINE_(?:START|END)|"
    r"SIDEBAR_(?:START|END)|TRAVEL_SEMANTIC_SHA256|"
    r"NOTION_(?:PLACE|EXPENSE)_DATABASE",
    re.I,
)
NFM_VISIBLE_ESCAPE_RE = re.compile(r"\\([\\*~`$\[\]<>{}|^])")
DAY_COLUMNS_RE = re.compile(
    r'<columns>\s*<column ratio="70">\s*(.*?)\s*</column>\s*'
    r'<column ratio="30">\s*(.*?)\s*</column>\s*</columns>',
    re.S,
)
PUBLISH_PLACEHOLDER_RE = re.compile(
    r"^(?:>\s*发布阶段在此创建(?:地点画廊|支出表格)数据库；不复制静态表格。|"
    r"\[打开(?:地点画廊|支出表格)数据库\]\([^\n]+\))\s*$",
    re.M,
)


class PublishBundleError(ValueError):
    """Raised when the publish source is not eligible for deterministic bundling."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PublishBundleError(f"JSON 读取失败: {path}: {exc}") from exc


def write_json_atomic(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def nfm_visible_text(value: str) -> str:
    """Normalize Notion-flavored Markdown escapes to their visible text."""
    return NFM_VISIBLE_ESCAPE_RE.sub(r"\1", value)


def split_artifact(artifact: str) -> tuple[str, str]:
    match = re.match(r"\A\ufeff?#\s+([^\r\n]+)\r?\n", artifact)
    if match is None:
        raise PublishBundleError("Notion artifact 需要以唯一一级标题承载页面标题")
    title = match.group(1).strip()
    body = artifact[match.end() :].lstrip("\r\n")
    if not title or not body:
        raise PublishBundleError("Notion artifact 需要同时包含标题与正文")
    if re.search(r"^#\s+", body, re.M):
        raise PublishBundleError("Notion artifact 仅使用页面标题一个一级标题")
    if INTERNAL_MARKER_RE.search(artifact):
        raise PublishBundleError("Notion artifact 正文需要由面向读者的内容块组成")
    return title, body.rstrip() + "\n"


def publishable_body(body: str) -> str:
    cleaned = PUBLISH_PLACEHOLDER_RE.sub("", body)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip("\r\n") + "\n"
    return cleaned


def build_publish_steps(body: str) -> list[dict[str, str]]:
    place = re.search(r"^## 地点收集\s*$", body, re.M)
    checklist = re.search(r"^## check List\s*$", body, re.M)
    expense = re.search(r"^## 支出\s*$", body, re.M)
    if place is None or checklist is None or expense is None or not (place.end() < checklist.start() < expense.end()):
        raise PublishBundleError("Notion 正文需要使用固定章节边界生成发布步骤")
    trailing = body[expense.end() :].strip()
    if trailing:
        raise PublishBundleError("支出标题后的内容由原生支出视图承载")
    before_places = body[: place.end()].strip("\r\n") + "\n"
    between_databases = body[checklist.start() : expense.end()].strip("\r\n") + "\n"
    return [
        {"kind": "markdown", "id": "before_places", "content": before_places},
        {"kind": "database_view", "database": "places", "view": "地点画廊"},
        {"kind": "markdown", "id": "between_databases", "content": between_databases},
        {"kind": "database_view", "database": "expenses", "view": "支出表格"},
    ]


def _content_lines(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def _heading_sections(body: str) -> list[str]:
    return [value.strip() for value in re.findall(r"^\s*##\s+(.+?)\s*$", body, re.M)]


def parse_page_structure(title: str, body: str) -> dict[str, Any]:
    sections = _heading_sections(body)
    if sections != SECTION_ORDER:
        raise PublishBundleError(f"二级章节需要按 {' → '.join(SECTION_ORDER)} 排列")

    itinerary = body.split("## 行程规划", 1)[1].split(
        '<callout icon="💡" color="yellow_bg">', 1
    )[0]
    # Retain order and attachment position while ignoring expiring URLs.
    extras = DAY_COLUMNS_RE.sub("\n[day]\n", itinerary)
    extras = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"![\1]", extras)
    day_cards: list[dict[str, Any]] = []
    for position, (timeline_text, sidebar_text) in enumerate(DAY_COLUMNS_RE.findall(itinerary), start=1):
        timeline_lines = _content_lines(timeline_text)
        sidebar_lines = _content_lines(sidebar_text)
        if not timeline_lines or not sidebar_lines:
            raise PublishBundleError(f"第 {position} 日左右栏需要包含首块与执行内容")
        date_match = re.fullmatch(r'###\s+(\d{2}\.\d{2})\s+\{color="yellow_bg"\}', timeline_lines[0])
        weather_match = re.fullmatch(r'###\s+(.+?)\s+\{color="blue_bg"\}', sidebar_lines[0])
        if date_match is None:
            raise PublishBundleError(f"第 {position} 日左栏首块需要是浅黄色 MM.DD")
        if weather_match is None or not weather_match.group(1).strip():
            raise PublishBundleError(f"第 {position} 日右栏首块需要是浅蓝色天气或城市链")
        timeline = [
            nfm_visible_text(re.sub(r"^-\s+", "", line))
            for line in timeline_lines[1:]
            if line.startswith("-")
        ]
        sidebar = [
            nfm_visible_text(line)
            for line in sidebar_lines[1:]
            if not line.startswith("###")
        ]
        day_cards.append(
            {
                "date": date_match.group(1),
                "weather": nfm_visible_text(weather_match.group(1).strip()),
                "timeline": timeline,
                "sidebar": sidebar,
            }
        )
    if not day_cards:
        raise PublishBundleError("行程规划需要包含至少一个 70/30 每日卡片")

    tips_match = re.search(
        r'<callout icon="💡" color="yellow_bg">(.*?)</callout>',
        body,
        re.S,
    )
    if tips_match is None:
        raise PublishBundleError("Tips 需要使用浅黄色 callout")
    tips_headings = [
        nfm_visible_text(value.strip())
        for value in re.findall(r"^\s*###\s+(.+?)\s*$", tips_match.group(1), re.M)
    ]
    if "信息核验" not in tips_headings:
        raise PublishBundleError("Tips 需要包含信息核验")

    checklist = body.split("## check List", 1)[1].split("## 支出", 1)[0]
    checklist_rows: list[dict[str, Any]] = []
    for row in re.findall(r"<columns>(.*?)</columns>", checklist, re.S):
        groups: list[dict[str, Any]] = []
        for column in re.findall(r'<column ratio="[^"]+">(.*?)</column>', row, re.S):
            lines = _content_lines(column)
            heading = re.fullmatch(r"###\s+(.+)", lines[0]) if lines else None
            if heading is None:
                raise PublishBundleError("check List 分组需要以三级标题开始")
            items = [
                nfm_visible_text(re.sub(r"^-\s+\[[ xX]\]\s*", "", line))
                for line in lines[1:]
                if re.match(r"^-\s+\[[ xX]\]", line)
            ]
            groups.append(
                {
                    "title": nfm_visible_text(heading.group(1).strip()),
                    "items": items,
                    "checked": [line.lower().startswith("- [x]") for line in lines[1:] if re.match(r"^-\s+\[[ xX]\]", line)],
                }
            )
        checklist_rows.append({"groups": groups})
    if [len(row["groups"]) for row in checklist_rows] != [3, 3, 2]:
        raise PublishBundleError("check List 需要使用 3+3+2 分栏")

    return {
        "title": title,
        "sections": sections,
        "day_cards": day_cards,
        "extras": [nfm_visible_text(x) for x in _content_lines(extras)],
        "tips": {
            "container": "callout",
            "color": "yellow_bg",
            "headings": tips_headings,
            "content": [nfm_visible_text(x) for x in _content_lines(tips_match.group(1))],
        },
        "checklist": {
            "row_column_counts": [len(row["groups"]) for row in checklist_rows],
            "rows": checklist_rows,
        },
    }


def _schema_field(name: str, field_type: str, options: Iterable[str] | None = None) -> dict[str, Any]:
    field: dict[str, Any] = {"name": name, "type": field_type}
    if options is not None:
        field["options"] = unique(str(value) for value in options)
    return field


def _image_values(row: dict[str, Any], packet_root: Path) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    for position, image in enumerate(sorted(
        row.get("images", []),
        key=lambda item: (item.get("sort_order", 10**9), str(item.get("asset_ref") or item.get("source_url") or "")),
    ), start=1):
        try:
            path, metadata = validate_asset_contract(image, packet_root, "notion")
        except ImageAssetError as exc:
            raise PublishBundleError(
                f"{row.get('id') or 'PLACE'} 第 {position} 张图片不可发布: {exc}"
            ) from exc
        asset_ref = str(image.get("asset_ref") or "").strip()
        values.append(
            {
                "name": path.name,
                "asset_ref": asset_ref,
                "upload_mode": "notion_native_file_upload",
                "asset": metadata,
                "caption": str(image.get("caption") or "").strip(),
                "source_kind": str(image.get("source_kind") or "").strip(),
            }
        )
    return values


def _creator_value(value: Any) -> dict[str, Any]:
    if isinstance(value, dict) and value.get("kind") == "current_user":
        return {"mode": "current_user"}
    if isinstance(value, dict):
        return {
            "mode": "person",
            "id": value.get("id"),
            "name": value.get("name"),
        }
    return {"mode": "person", "id": None, "name": str(value or "")}


def build_place_database(packet: dict[str, Any], packet_root: Path) -> dict[str, Any]:
    database = packet.get("places_database", {})
    policy = database.get("field_policy", {})
    rows = ordered(database.get("records", []))
    schema = [_schema_field("地点", "title")]
    if policy.get("region_enabled"):
        schema.append(_schema_field("地区", "select", (str(row.get("region") or "") for row in rows)))
    schema.extend(
        [
            _schema_field("安排情况", "select", (planning_role_label(packet, row) for row in rows)),
            _schema_field("适用情境", "rich_text"),
            _schema_field("分类", "select", (str(row.get("category") or "") for row in rows)),
            _schema_field("标签", "multi_select", (str(tag) for row in rows for tag in row.get("tags", []))),
            _schema_field("备注/攻略", "rich_text"),
        ]
    )
    fields = active_fields(rows)
    for label, _, kind in fields:
        schema.append(_schema_field(label, kind, RATINGS if kind == "select" else None))
    if policy.get("reservation_enabled"):
        schema.append(_schema_field("预约情况", "rich_text"))
    schema.extend([_schema_field("停车建议", "rich_text"), _schema_field("图片", "files")])

    records: list[dict[str, Any]] = []
    for row in rows:
        properties: dict[str, Any] = {"地点": str(row.get("name") or "")}
        if policy.get("region_enabled"):
            properties["地区"] = str(row.get("region") or "")
        properties.update(
            {
                "安排情况": planning_role_label(packet, row),
                "适用情境": str(row.get("suitability_note") or ""),
                "分类": str(row.get("category") or ""),
                "标签": unique(str(tag) for tag in row.get("tags", [])),
                "备注/攻略": str(row.get("guide_notes") or ""),
            }
        )
        if policy.get("reservation_enabled"):
            reservation = row.get("reservation", {})
            properties["预约情况"] = (
                str(reservation.get("instruction") or "") if reservation.get("required") else "无需预约"
            )
        for label, key, _ in fields:
            properties[label] = str(row.get(key) or "")
        properties["停车建议"] = str(row.get("parking_advice") or "")
        properties["图片"] = _image_values(row, packet_root)
        records.append(
            {
                "source_record_id": str(row.get("id") or ""),
                "identity": properties["地点"],
                "properties": properties,
            }
        )
    cover_property = "图片" if any(record["properties"]["图片"] for record in records) else None
    return {
        "key": "places",
        "title": "地点收集",
        "primary_property": "地点",
        "schema": schema,
        "records": records,
        "views": [
            {
                "name": "地点画廊",
                "type": "gallery",
                "inline": True,
                "section": "地点收集",
                "cover_property": cover_property,
            }
        ] + _place_views(database, rows, cover_property),
    }


def _place_views(database, rows, cover):
    if not database.get("group_views"):
        return []
    # Preserve the complete gallery. Filtered tabs share the original data source.
    roles = [("安排情况", role) for role in ("已安排", "备选", "推荐")]
    categories = [("分类", kind) for kind in sorted({row["category"] for row in rows})]
    return [{"name": f"{prop} · {value}", "type": "gallery", "cover_property": cover,
             "filter": {"property": prop, "select": {"equals": value}}}
            for prop, value in roles + categories if prop == "分类" or any(
                row.get("planning_role") == {"已安排":"scheduled", "备选":"fallback", "推荐":"recommended"}[value]
                for row in rows)]


def build_expense_database(packet: dict[str, Any]) -> dict[str, Any]:
    database = packet.get("expenses_database", {})
    rows = ordered(database.get("records", []))
    schema = [
        _schema_field("项目", "title"),
        _schema_field("预估支出", "number"),
        _schema_field("实际支出", "number"),
        _schema_field("分类", "select", (str(row.get("category") or "") for row in rows)),
        _schema_field("创建人", "people"),
        _schema_field("状态", "select", ["待办", "已完成"]),
        _schema_field("预订链接", "url"),
    ]
    records = [
        {
            "source_record_id": str(row.get("id") or ""),
            "identity": str(row.get("item") or ""),
            "properties": {
                "项目": str(row.get("item") or ""),
                "预估支出": row.get("estimated_amount"),
                "实际支出": row.get("actual_amount"),
                "分类": str(row.get("category") or ""),
                "创建人": _creator_value(row.get("creator")),
                "状态": str(row.get("status") or ""),
                "预订链接": row.get("booking_url"),
            },
        }
        for row in rows
    ]
    return {
        "key": "expenses",
        "title": "支出",
        "currency": str(database.get("currency") or "CNY"),
        "primary_property": "项目",
        "schema": schema,
        "records": records,
        "views": [
            {
                "name": "支出表格",
                "type": "table",
                "inline": True,
                "section": "支出",
                "cover_property": None,
            }
        ],
    }


def database_expectation(database: dict[str, Any]) -> dict[str, Any]:
    field_types = {field["name"]: field["type"] for field in database["schema"]}
    records: list[dict[str, Any]] = []
    for record in database["records"]:
        properties: dict[str, Any] = {}
        for name, value in record["properties"].items():
            if name == "图片":
                properties[name] = [
                    {
                        "name": image["name"],
                        "sha256": image["asset"]["sha256"],
                        "mime_type": image["asset"]["mime_type"],
                        "bytes": image["asset"]["bytes"],
                        "width": image["asset"]["width"],
                        "height": image["asset"]["height"],
                    }
                    for image in value
                ]
            elif name == "创建人" and isinstance(value, dict) and value.get("mode") == "current_user":
                properties[name] = "current_user"
            elif field_types.get(name) == "multi_select" and isinstance(value, list):
                properties[name] = sorted(str(item) for item in value)
            else:
                properties[name] = value
        records.append({"properties": properties})
    records.sort(key=canonical_json)
    return {
        "title": database["title"],
        "primary_property": database["primary_property"],
        "schema": [
            {
                "name": field["name"],
                "type": field["type"],
                **({"options": sorted(field["options"])} if "options" in field else {}),
            }
            for field in database["schema"]
        ],
        "record_count": len(database["records"]),
        "record_identities": sorted(str(record["identity"]) for record in database["records"]),
        "records": records,
        "views": database["views"],
    }


def build_publish_bundle(packet: dict[str, Any], artifact: str, packet_root: Path) -> dict[str, Any]:
    report = Report()
    _validate_update_control(packet, report)
    validate_route_maps(packet, report, packet_root)
    validate_constraints(packet, report)
    validate_reader_copy(packet, report)
    validate_details(packet, report)
    if not report.ok:
        raise PublishBundleError(" | ".join(report.errors))
    artifact_report = validate_document(artifact, "notion", packet)
    if not artifact_report.ok:
        raise PublishBundleError("Notion artifact 验证未通过: " + " | ".join(artifact_report.errors))

    title, artifact_body = split_artifact(artifact)
    if title != str(packet.get("title") or ""):
        raise PublishBundleError("Notion artifact 标题需要与已验证工作包一致")
    body = publishable_body(artifact_body)
    page_structure = parse_page_structure(title, body)
    partial = packet.get("update_control", {}).get("mode") == "partial"
    publish_steps = steps_for_update(packet) if partial else build_publish_steps(body)
    maps = [(day["id"], day.get("route_map") or {}) for day in packet["days"]]
    maps.append(("trip", packet.get("trip", {}).get("amap_map") or {}))
    uploads = [
        {"scope": scope, "asset_ref": route["asset_ref"], "asset": route["asset"],
         "upload_mode": "notion_native_file_upload"}
        for scope, route in maps if route.get("asset_ref")
    ]
    databases = {
        "places": build_place_database(packet, packet_root),
        "expenses": build_expense_database(packet),
    }
    expected_structure = {
        "page": {
            **page_structure,
            "inline_views": [
                {"database": "places", **databases["places"]["views"][0]},
                {"database": "expenses", **databases["expenses"]["views"][0]},
            ],
        },
        "databases": {
            key: database_expectation(database) for key, database in databases.items()
        },
    }
    bundle: dict[str, Any] = {
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "source": {
            "work_packet_schema_version": packet.get("schema_version"),
            "asset_base": "work_packet_directory",
            "work_packet_sha256": sha256_json(packet),
            "work_packet_semantic_sha256": semantic_hash(packet),
            "notion_artifact_sha256": sha256_text(artifact),
            "validation_status": "pass",
        },
        "target": {
            "parent_page_id": packet.get("profile", {}).get("output_policy", {}).get("notion_parent_id"),
            "mode": "partial" if partial else "create",
            **({"page_url": packet.get("platform_resources", {}).get("notion", {}).get("page_url"),
                "requires_live_diff": True, "write_only_publish_steps": True} if partial else {}),
        },
        "page": {
            "title": title,
            "body": body,
            "publish_steps": publish_steps,
            "map_uploads": uploads,
        },
        "databases": databases,
        "expected": {
            "structure": expected_structure,
            "structure_sha256": sha256_json(expected_structure),
        },
    }
    bundle["bundle_sha256"] = sha256_json(bundle)
    return bundle


def validate_bundle_integrity(bundle: dict[str, Any]) -> None:
    if bundle.get("bundle_schema_version") != BUNDLE_SCHEMA_VERSION:
        raise PublishBundleError(f"bundle_schema_version 需要是 {BUNDLE_SCHEMA_VERSION}")
    expected = bundle.get("expected", {})
    structure = expected.get("structure")
    if not isinstance(structure, dict) or expected.get("structure_sha256") != sha256_json(structure):
        raise PublishBundleError("发布包 expected structure 哈希需要与结构一致")
    claimed = bundle.get("bundle_sha256")
    unsigned = dict(bundle)
    unsigned.pop("bundle_sha256", None)
    if not isinstance(claimed, str) or claimed != sha256_json(unsigned):
        raise PublishBundleError("发布包完整性哈希需要与内容一致")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="从已验证 Notion artifact 生成确定性发布包")
    parser.add_argument("work_packet", type=Path)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        packet = load_json(args.work_packet)
        if not isinstance(packet, dict):
            raise PublishBundleError("工作包顶层需要是 JSON object")
        artifact = args.artifact.read_text(encoding="utf-8")
        bundle = build_publish_bundle(packet, artifact, args.work_packet.resolve().parent)
        write_json_atomic(args.output, bundle)
    except (OSError, PublishBundleError) as exc:
        print(json.dumps({"status": "fail", "errors": [str(exc)]}, ensure_ascii=False, sort_keys=True))
        return 1
    print(json.dumps({"status": "pass", "output": str(args.output)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
