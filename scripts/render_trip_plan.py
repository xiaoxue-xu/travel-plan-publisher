#!/usr/bin/env python3
"""Deterministically render work-packet v6 for Markdown, Notion, or Feishu."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from html import escape as html_escape
from pathlib import Path
from typing import Any, Iterable

from weather_lookup import weather_emoji
from travel_details import MEAL_LABEL, PLACE_FIELDS, active_fields, resolved_meals, task
from route_maps import route_summary
from trip_constraints import option_sections


SECTION_ORDER = ["行程规划", "Tips", "地点收集", "check List", "支出"]
MEAL_ORDER = {name: pos for pos, name in enumerate(MEAL_LABEL)}
CHECKLIST_GROUPS = [
    ("important", "❗️ 重要"),
    ("electronics", "📱 电子用品"),
    ("daily", "🦷 日用品"),
    ("clothing", "👕 衣物"),
    ("medical", "💊 医药包"),
    ("cosmetics", "💄 化妆品"),
    ("bring", "📂 带去"),
    ("take_home", "🧰 带走"),
]
CHECKLIST_ROWS = (
    CHECKLIST_GROUPS[0:3],
    CHECKLIST_GROUPS[3:6],
    CHECKLIST_GROUPS[6:8],
)
YELLOW_BG = "#FFF4CC"
BLUE_BG = "#E8F3FF"
PLANNING_ROLE_LABELS = {
    "scheduled": "已安排",
    "fallback": "备选",
    "recommended": "推荐",
}


def load_packet(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        packet = json.load(handle)
    if not isinstance(packet, dict):
        raise ValueError("工作包顶层必须是 JSON object")
    return packet


def ordered(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda item: (item.get("sort_order", 10**9), str(item.get("id", ""))))


def unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _index(packet: dict[str, Any], section: str) -> dict[str, dict[str, Any]]:
    if section == "places":
        rows = packet.get("places_database", {}).get("records", [])
    elif section == "cities":
        rows = packet.get("cities", [])
    elif section == "decisions":
        rows = packet.get("decisions", [])
    else:
        rows = []
    return {str(row.get("id")): row for row in rows if row.get("id")}


def place_name(ref: str | None, places: dict[str, dict[str, Any]]) -> str:
    if not ref:
        return ""
    return str(places.get(ref, {}).get("name") or ref)


def _legacy_place_roles(packet: dict[str, Any]) -> dict[str, str]:
    """Infer publication roles for v6.0/v6.1 without changing old packets.

    A legacy ``selected=true`` value did not distinguish itinerary anchors,
    real fallbacks, and researched-but-unused choices.  References are the
    least ambiguous migration source, so primary itinerary/sidebar references
    win over alternative references; every other published row is a
    recommendation.
    """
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
    return {
        str(row.get("id")): (
            "scheduled"
            if str(row.get("id")) in scheduled
            else "fallback"
            if str(row.get("id")) in fallback
            else "recommended"
        )
        for row in packet.get("places_database", {}).get("records", [])
        if isinstance(row, dict) and row.get("id")
    }


def planning_role(packet: dict[str, Any], row: dict[str, Any]) -> str:
    if packet.get("schema_version") == "6.2":
        role = str(row.get("planning_role") or "").strip()
        if role in PLANNING_ROLE_LABELS:
            return role
    return _legacy_place_roles(packet).get(str(row.get("id")), "recommended")


def planning_role_label(packet: dict[str, Any], row: dict[str, Any]) -> str:
    return PLANNING_ROLE_LABELS[planning_role(packet, row)]


def day_date_label(day: dict[str, Any], position: int) -> str:
    label = str(day.get("label") or "").strip()
    date = str(day.get("date") or "").strip()
    if re.fullmatch(r"\d{2}\.\d{2}", label):
        return label
    match = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", date)
    if match:
        return f"{match.group(1)}.{match.group(2)}"
    return label or f"第{position}天"


def _sentence(value: Any) -> str:
    text = str(value or "").strip().strip("；; ").rstrip("，,")
    return text if not text or text.endswith(("。", "！", "？", "!", "?", "…", ".")) else text + "。"


def _event_action(event: dict[str, Any]) -> str:
    action = str(event.get("activity") or "").strip().rstrip("。")
    if event.get("kind") == "transit":
        action = re.sub(r"^(?:到达|抵达)后(?:[，, ]+|(?=先|再|开始|办理|沿|步行|吃))", "", action)
    return re.sub(r"^(提前|错峰|稍晚)?(早餐|午餐|晚餐|夜宵)$", r"\1吃\2", action)


def _event_note(event: dict[str, Any]) -> str:
    text = str(event.get("note") or "").strip()
    return _sentence(re.sub(r"^备注\s*[:：]\s*", "", text))


def reader_events(day: dict[str, Any]) -> list[dict[str, Any]]:
    """Fold only a repeated arrival action. Keep the underlying event ledger intact."""
    result: list[dict[str, Any]] = []
    for event in ordered(day.get("timeline", [])):
        prev = result[-1] if result else {}
        if (
            prev.get("kind") == "transit" and event.get("kind") == "onsite"
            and (prev.get("arrival_day_offset") or 0) == (event.get("start_day_offset") or 0)
            and prev.get("arrival_time") and prev["arrival_time"] == event.get("start_time")
            and prev.get("destination") and prev["destination"] == event.get("destination")
            and prev.get("place_ref") == event.get("place_ref")
            and prev.get("traveler_ids") == event.get("traveler_ids")
            and _event_action(prev) == _event_action(event)
        ):
            notes = unique([_event_note(prev), _event_note(event)])
            result[-1] = {**prev, "note": "".join(notes)}
            continue
        result.append(event)
    return result


def render_event(event: dict[str, Any], places: dict[str, dict[str, Any]]) -> str:
    start = str(event.get("start_time") or "").strip()
    if event.get("start_day_offset") == 1:
        start = "次日 " + start
    destination = str(event.get("destination") or "").strip()
    if not destination and event.get("place_ref"):
        destination = place_name(str(event["place_ref"]), places)
    activity = _event_action(event)
    if event.get("kind") == "transit":
        origin = str(event.get("origin") or "").strip()
        mode = str(event.get("transport_mode") or "").strip()
        arrival = str(event.get("arrival_time") or "").strip()
        offset = int(event.get("arrival_day_offset") or 0)
        arrival_text = f"次日 {arrival}" if offset == 1 else arrival
        if mode in {"步行", "自驾", "驾车", "开车", "打车", "骑行"}:
            movement = f"从{origin}{mode}出发"
        elif mode in {"高铁", "地铁", "火车", "公交车", "出租车", "轮渡", "飞机"}:
            movement = f"从{origin}坐{mode}出发"
        else:
            movement = f"从{origin}出发，{mode}"
        text = f"{start} {movement}，预计 {arrival_text} 到{destination}，{_sentence(activity)}"
    else:
        # An on-site action (e.g. waking up or checking out) is not an arrival.
        if activity.startswith((f"在{destination}", f"到{destination}", f"从{destination}")):
            action = activity
        elif activity.startswith("起床"):
            action = activity
        else:
            action = f"在{destination}{activity}"
        text = f"{start} {_sentence(action)}"
    if event.get("drive"):
        from trip_constraints import drive_note

        drive = _sentence(drive_note(event))
        if drive not in text:
            text += drive
    note = _event_note(event)
    return text if text.endswith(note) else text + note


def _city_display_name(
    day: dict[str, Any],
    city_id: str,
    city: dict[str, Any],
    observation: dict[str, Any] | None,
) -> str:
    day_labels = day.get("city_display_names", {})
    if isinstance(day_labels, dict):
        day_label = str(day_labels.get(city_id) or "").strip()
        if day_label:
            return day_label
    if observation:
        observation_label = str(observation.get("display_name") or "").strip()
        if observation_label:
            return observation_label
    return str(
        city.get("itinerary_label")
        or city.get("display_name")
        or city.get("name")
        or city.get("weather_city_name")
        or city_id
    )


def weather_text(day: dict[str, Any], cities: dict[str, dict[str, Any]]) -> str:
    sequence = unique(str(value) for value in day.get("city_sequence", []))
    weather = day.get("sidebar", {}).get("weather", {})
    observations = {
        str(item.get("city_id")): item for item in weather.get("observations", []) if item.get("city_id")
    }
    available = weather.get("status") == "available"
    parts: list[str] = []
    for city_id in sequence:
        city = cities.get(city_id, {})
        observation = observations.get(city_id)
        name = _city_display_name(day, city_id, city, observation)
        if available and observation:
            emoji = weather_emoji(observation.get("condition"))
            low = observation.get("low_c")
            high = observation.get("high_c")
            if low is not None and high is not None:
                name += f"{emoji}{format_number(low)}℃~{format_number(high)}℃"
        parts.append(name)
    return "——".join(parts) or "未提供城市"


def lodging_text(day: dict[str, Any], places: dict[str, dict[str, Any]]) -> str:
    lodging = day.get("sidebar", {}).get("lodging", {})
    if lodging.get("status") == "not_required":
        return ""
    primary = place_name(lodging.get("place_ref"), places) or lodging.get("label", "")
    alternative = lodging.get("alternative")
    if alternative:
        alt = place_name(alternative.get("place_ref"), places)
        trigger = str(alternative.get("trigger") or "").strip()
        reason = str(alternative.get("reason") or "").strip()
        primary += f"（{trigger}就去{alt}，{reason}）"
    return primary


def meals_text(day: dict[str, Any], places: dict[str, dict[str, Any]]) -> list[str]:
    meals = resolved_meals(day, places)
    meals = sorted(
        meals,
        key=lambda item: (
            MEAL_ORDER.get(str(item.get("meal_type")), 99),
            item.get("sort_order", 10**9),
            str(item.get("place_ref", "")),
        ),
    )
    result: list[str] = []
    for meal in meals:
        meal_type = str(meal.get("meal_type") or "")
        label = MEAL_LABEL.get(meal_type, meal_type or "就餐")
        value = place_name(meal.get("place_ref"), places) or meal.get("label", "")
        note = str(meal.get("note") or "").strip()
        if note:
            value += f"（{note}）"
        alternative = meal.get("alternative")
        if alternative:
            alt = place_name(alternative.get("place_ref"), places)
            trigger = str(alternative.get("trigger") or "").strip()
            reason = str(alternative.get("reason") or "").strip()
            value += f"；{trigger}就去{alt}，{reason}"
        result.append(f"{label}：{value}")
    return result


def format_number(value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value)


def semantic_manifest(packet: dict[str, Any]) -> dict[str, Any]:
    places = _index(packet, "places")
    cities = _index(packet, "cities")
    return {
        "schema_version": packet.get("schema_version"),
        "title": packet.get("title"),
        "days": [
            {
                "id": day.get("id"),
                "date_label": day_date_label(day, position),
                "weather": weather_text(day, cities),
                "timeline": [
                    render_event(event, places)
                    for event in reader_events(day)
                ],
                "lodging": lodging_text(day, places),
                "meals": meals_text(day, places),
                "tasks": [task(x) for x in day.get("daily_tasks", [])],
                "route": day.get("route_map"),
            }
            for position, day in enumerate(packet.get("days", []), start=1)
        ],
        "options": option_sections(packet),
        "amap_map": packet.get("trip", {}).get("amap_map"),
        "tips": _tips_blocks(packet),
        "places": [
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "region": row.get("region"),
                "planning_role": planning_role(packet, row),
                "planning_role_label": planning_role_label(packet, row),
                "suitability_note": row.get("suitability_note"),
                "category": row.get("category"),
                "tags": unique(str(tag) for tag in row.get("tags", [])),
                **{key: row.get(key) for _, key, _ in PLACE_FIELDS if row.get(key)},
                "guide_notes": row.get("guide_notes"),
                "reservation": row.get("reservation"),
                "parking_advice": row.get("parking_advice"),
                "images": [
                    {
                        "asset_ref": image.get("asset_ref"),
                        "sha256": (image.get("asset") or {}).get("sha256"),
                        "caption": image.get("caption"),
                    }
                    for image in ordered(row.get("images", []))
                ],
            }
            for row in ordered(packet.get("places_database", {}).get("records", []))
        ],
        "expenses": [
            {
                "id": row.get("id"),
                "item": row.get("item"),
                "estimated": row.get("estimated_amount"),
                "actual": row.get("actual_amount"),
                "category": row.get("category"),
                "creator": row.get("creator"),
                "status": row.get("status"),
                "booking_url": row.get("booking_url"),
            }
            for row in ordered(packet.get("expenses_database", {}).get("records", []))
        ],
        "checklist": {
            key: [task(value) for value in packet.get("checklist", {}).get(key, [])]
            for key, _ in CHECKLIST_GROUPS
        },
    }


def semantic_hash(packet: dict[str, Any]) -> str:
    payload = json.dumps(semantic_manifest(packet), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _tips_blocks(packet: dict[str, Any]) -> list[tuple[str, list[str]]]:
    tips = packet.get("tips", {})
    decisions = _index(packet, "decisions")
    days = {str(day.get("id")): day for day in packet.get("days", [])}
    route = str(tips.get("route_summary") or tips.get("overall_route") or "").strip()
    notes = [str(note).strip() for note in tips.get("notes", []) if str(note).strip()]
    if not route and notes:
        route, notes = notes[0], notes[1:]
    blocks: list[tuple[str, list[str]]] = []
    if route:
        blocks.append(("总体路线", [route]))

    decision_lines: list[str] = []
    decision_order = [str(value) for value in tips.get("decision_order", [])]
    decision_order += [key for key in decisions if key not in decision_order]
    for decision_id in decision_order:
        decision = decisions.get(decision_id)
        if not decision:
            continue
        day = days.get(str(decision.get("day_id")), {})
        prefix = day_date_label(day, 1) + " " if day.get("date") or day.get("label") else ""
        parts = unique(_sentence(decision.get(key)) for key in ("decision", "reason", "tradeoff"))
        if parts:
            text = "".join(parts)
            decision_lines.append(text if text.startswith(prefix.strip()) else prefix + text)
    if decision_lines:
        blocks.append(("为什么这样安排", unique(decision_lines)))

    reminders = notes + [str(value).strip() for value in tips.get("important_reminders", []) if str(value).strip()]
    rechecks = [str(value).strip() for value in tips.get("recheck_items", []) if str(value).strip()]
    reminders = unique(_sentence(value) for value in reminders)
    if reminders:
        blocks.append(("重要提醒", reminders))

    contingencies: list[str] = []
    for item in tips.get("contingencies", []):
        trigger = str(item.get("trigger") or "").strip().rstrip("，。；")
        action = str(item.get("action") or "").strip()
        reason = str(item.get("reason") or "").strip().rstrip("。")
        line = f"{trigger} → {action}"
        if reason:
            line += f"（{reason}）"
        contingencies.append(line)
    if contingencies:
        blocks.append(("Plan B", unique(contingencies)))

    checked_at = str(packet.get("sources_checked_at") or "未记录")
    info = [f"核对日期：{checked_at}"]
    info.extend(item for item in unique(_sentence(value) for value in rechecks) if item not in reminders)
    blocks.append(("信息核验", info))
    return blocks


def _notion_tips(packet: dict[str, Any]) -> list[str]:
    lines = ['<callout icon="💡" color="yellow_bg">', "\t## Tips", ""]
    for heading, values in _tips_blocks(packet):
        lines.extend([f"\t### {heading}", ""])
        if heading == "总体路线":
            lines.extend([f"\t{values[0]}", ""])
        else:
            lines.extend([f"\t- {value}" for value in values] + [""])
    lines.extend(["</callout>", ""])
    return lines


def _local_tips(packet: dict[str, Any]) -> list[str]:
    lines = [
        f'<section class="travel-tips" style="background-color:{YELLOW_BG}; padding:16px 18px; border-radius:8px;">',
        "<h2>Tips</h2>",
    ]
    for heading, values in _tips_blocks(packet):
        lines.append(f"<h3>{html_escape(heading)}</h3>")
        if heading == "总体路线":
            lines.append(f"<p>{html_escape(values[0])}</p>")
        else:
            lines.append("<ul>")
            lines.extend(f"<li>{html_escape(value)}</li>" for value in values)
            lines.append("</ul>")
    lines.extend(["</section>", ""])
    return lines


def _markdown_places(packet: dict[str, Any]) -> list[str]:
    database = packet.get("places_database", {})
    policy = database.get("field_policy", {})
    columns: list[tuple[str, str]] = [("地点", "name")]
    if policy.get("region_enabled"):
        columns.append(("地区", "region"))
    columns.extend(
        [
            ("安排情况", "planning_role"),
            ("适用情境", "suitability_note"),
            ('分类', "category"),
            ('标签', "tags"),
            ('备注/攻略', "guide_notes"),
        ]
    )
    columns.extend((label, key) for label, key, _ in active_fields(database.get("records", [])))
    if policy.get("reservation_enabled"):
        columns.append(("预约情况", "reservation"))
    columns.extend([('停车建议', "parking_advice"), ('图片', "images")])
    lines = ["| " + " | ".join(label for label, _ in columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for row in ordered(database.get("records", [])):
        values: list[str] = []
        for _, field in columns:
            value: Any = row.get(field)
            if field == "planning_role":
                value = planning_role_label(packet, row)
            elif field == "tags":
                value = "、".join(unique(str(tag) for tag in value or []))
            elif field == "reservation":
                reservation = value or {}
                value = str(reservation.get("instruction") or "") if reservation.get("required") else "无需预约"
            elif field == "navigation_url" and value:
                value = f"[导航]({value})"
            elif field == "images":
                image_values = []
                for image in sorted(
                    value or [],
                    key=lambda item: (item.get("sort_order", 10**9), str(item.get("asset_ref") or "")),
                ):
                    asset_ref = str(image.get("asset_ref") or "").strip()
                    if asset_ref:
                        caption = str(image.get("caption") or row.get("name") or "地点图片")
                        caption = caption.replace("[", "").replace("]", "")
                        image_values.append(f"![{caption}]({asset_ref})")
                value = "<br>".join(item for item in image_values if item)
            values.append(md_cell(format_number(value)))
        lines.append("| " + " | ".join(values) + " |")
    if len(lines) == 2:
        lines.append("| " + " | ".join("" for _ in columns) + " |")
    return lines


def _markdown_expenses(packet: dict[str, Any]) -> list[str]:
    database = packet.get("expenses_database", {})
    currency = str(database.get("currency") or "CNY")
    lines = [f">币种：{currency}", "", "| 项目 | 预估支出 | 实际支出 | 分类 | 创建人 | 状态 | 预订链接 |", "| --- | ---: | ---: | --- | --- | --- | --- |"]
    for row in ordered(database.get("records", [])):
        creator = row.get("creator", {})
        if isinstance(creator, dict) and creator.get("kind") == "current_user":
            creator_text = "当前用户"
        else:
            creator_text = str(creator.get("name") if isinstance(creator, dict) else creator or "")
        values = [
            row.get("item", ""),
            format_number(row.get("estimated_amount")),
            format_number(row.get("actual_amount")),
            row.get("category", ""),
            creator_text,
            row.get("status", ""),
            row.get("booking_url") or "",
        ]
        lines.append("| " + " | ".join(md_cell(str(value)) for value in values) + " |")
    if len(lines) == 4:
        lines.append("|  |  |  |  |  |  |  |")
    return lines


def md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", "<br>")


def _checklist_note(packet: dict[str, Any]) -> str:
    checklist = packet.get("checklist", {})
    return str(
        checklist.get("grouping_note")
        or checklist.get("description")
        or checklist.get("note")
        or ""
    ).strip()


def _check(value, platform):
    text, checked = task(value)
    if platform == "notion":
        return f"\t\t- [{'x' if checked else ' '}] {text}"
    if platform == "local":
        flag = " checked" if checked else ""
        return f'<label><input type="checkbox"{flag} disabled> {html_escape(text)}</label><br>'
    return "      " + _xml_text("checkbox", text, checked=str(checked).lower())


def _sidebar_lines(day, places, platform):
    stay = lodging_text(day, places)
    prefix = "入住" if day.get("sidebar", {}).get("lodging", {}).get("status") == "hotel" else "过夜"
    lines = ([f"{prefix}：{stay}"] if stay else []) + meals_text(day, places)
    tasks = day.get("daily_tasks", [])
    if platform == "local":
        result = [f"<p>{html_escape(line)}</p>" for line in lines]
        heading = "<strong>当天要做</strong><br>"
    elif platform == "notion":
        result = ["\t\t" + line for line in lines]
        heading = "\t\t**当天要做**"
    else:
        result = ["      " + _xml_text("paragraph", line) for line in lines]
        heading = "      <paragraph>当天要做</paragraph>"
    if tasks:
        result.append(heading)
        result.extend(_check(item, platform) for item in tasks)
    return result


def _media_line(label, path, platform, image=False):
    if platform == "feishu":
        if image:
            return "  " + _xml_text("image", label, src=path)
        return "  " + _xml_text("a", label, href=path)
    prefix = "!" if image else "- "
    return f"{prefix}[{label.replace('[', '【').replace(']', '】')}]({path})"


def _route_lines(day, platform):
    result = []
    asset = day.get("route_map", {}).get("asset_ref")
    if asset:
        result.append(_media_line(f"{day.get('date') or '当天'}路线", asset, platform, True))
    result.extend(_media_line(label, url, platform) for label, url in route_summary(day))
    return result + ([""] if result else [])


def _trip_extras(packet, platform):
    lines = []
    amap = packet.get("trip", {}).get("amap_map")
    if amap:
        if amap.get("asset_ref"):
            lines.append(_media_line("扫码在高德打开全程地图", amap["asset_ref"], platform, True))
        if platform == "local" or not amap.get("asset_ref"):
            lines.append(_media_line("用高德打开全程地图", amap["uri"], platform))
        lines.append("")
    for title, steps in option_sections(packet):
        if platform == "notion":
            lines.append(f"▶ {title}")
            lines.extend("\t" + line for line in steps)
        elif platform == "feishu":
            lines.append("  " + _xml_text("heading", title, level="3", folded="true"))
            lines.extend("  " + _xml_text("paragraph", line) for line in steps)
        else:
            lines.append(f"<details><summary>{html_escape(title)}</summary>")
            lines.extend(f"<p>{html_escape(line)}</p>" for line in steps)
            lines.append("</details>")
        lines.append("")
    return lines


def _notion_checklist(packet: dict[str, Any]) -> list[str]:
    checklist = packet.get("checklist", {})
    lines: list[str] = []
    note = _checklist_note(packet)
    if note:
        lines.extend([note, ""])
    for row in CHECKLIST_ROWS:
        lines.append("<columns>")
        for index, (key, label) in enumerate(row):
            ratio = "50" if len(row) == 2 else "33.34" if index == 2 else "33.33"
            lines.extend([f'\t<column ratio="{ratio}">', f"\t\t### {label}"])
            values = checklist.get(key, []) or [""]
            lines.extend(_check(value, "notion") for value in values)
            lines.append("\t</column>")
        lines.extend(["</columns>", ""])
    return lines


def _local_checklist(packet: dict[str, Any]) -> list[str]:
    checklist = packet.get("checklist", {})
    lines: list[str] = []
    note = _checklist_note(packet)
    if note:
        lines.append(f"<p>{html_escape(note)}</p>")
    lines.append(
        '<table class="travel-checklist" data-layout="3+3+2" '
        'style="width:100%; table-layout:fixed; border-collapse:collapse;">'
    )
    for row_number, row in enumerate(CHECKLIST_ROWS, start=1):
        lines.append(f'<tr data-checklist-row="{row_number}" data-columns="{len(row)}">')
        for key, label in row:
            lines.append('<td style="vertical-align:top; padding:10px; border:1px solid #E5E7EB;">')
            lines.append(f"<strong>{html_escape(label)}</strong><br>")
            for value in checklist.get(key, []) or [""]:
                lines.append(_check(value, "local"))
            lines.append("</td>")
        lines.append("</tr>")
    lines.extend(["</table>", ""])
    return lines


def render_local(packet: dict[str, Any]) -> str:
    places = _index(packet, "places")
    cities = _index(packet, "cities")
    lines = [f"# {packet.get('title', '')}", "", "## 行程规划", ""]
    for position, day in enumerate(packet.get("days", []), start=1):
        day_id = str(day.get("id") or f"DAY{position:02d}")
        lines.extend(
            [
                f"<!-- DAY_CARD_START:{day_id} -->",
                f'<table class="travel-day-card" data-day="{html_escape(day_id, quote=True)}" '
                'style="width:100%; table-layout:fixed; border-collapse:collapse;">',
                '<colgroup><col style="width:70%;"><col style="width:30%;"></colgroup>',
                "<tr>",
                f'<th style="background-color:{YELLOW_BG}; text-align:left; padding:9px 12px;">'
                f"{html_escape(day_date_label(day, position))}</th>",
                f'<th style="background-color:{BLUE_BG}; text-align:left; padding:9px 12px;">'
                f"{html_escape(weather_text(day, cities))}</th>",
                "</tr>",
                "<tr>",
                '<td style="vertical-align:top; padding:10px 12px;">',
                f"<!-- TIMELINE_START:{day_id} -->",
            ]
        )
        for event in reader_events(day):
            lines.append(f"<p>{html_escape(render_event(event, places))}</p>")
        lines.extend(
            [
                f"<!-- TIMELINE_END:{day_id} -->",
                "</td>",
                '<td style="vertical-align:top; padding:10px 12px;">',
                f"<!-- SIDEBAR_START:{day_id} -->",
            ]
        )
        lines.extend(_sidebar_lines(day, places, "local"))
        lines.extend(
            [
                f"<!-- SIDEBAR_END:{day_id} -->",
                "</td>",
                "</tr>",
                "</table>",
                f"<!-- DAY_CARD_END:{day_id} -->",
                "",
            ]
        )
        lines.extend(_route_lines(day, "local"))
    lines.extend(_trip_extras(packet, "local"))
    lines.extend(_local_tips(packet))
    lines.extend(["## 地点收集", "", "<!-- PLACE_DATABASE_LOCAL -->"] + _markdown_places(packet) + [""])
    lines.extend(["## check List", ""] + _local_checklist(packet))
    lines.extend(["## 支出", "", "<!-- EXPENSE_DATABASE_LOCAL -->"] + _markdown_expenses(packet) + [""])
    lines.append(f"<!-- TRAVEL_SEMANTIC_SHA256:{semantic_hash(packet)} -->")
    return "\n".join(lines).rstrip() + "\n"


def _notion_day(day: dict[str, Any], position: int, places: dict[str, Any], cities: dict[str, Any]) -> list[str]:
    lines = [
        "<columns>",
        '\t<column ratio="70">',
        f'\t\t### {day_date_label(day, position)} {{color="yellow_bg"}}',
        "",
    ]
    for event in reader_events(day):
        lines.append(f"\t\t- {render_event(event, places)}")
    lines.extend(
        [
            "\t</column>",
            '\t<column ratio="30">',
            f'\t\t### {weather_text(day, cities)} {{color="blue_bg"}}',
            "",
        ]
    )
    lines.extend(_sidebar_lines(day, places, "notion"))
    lines.extend(["\t</column>", "</columns>", ""])
    return lines


def render_notion(packet: dict[str, Any]) -> str:
    places = _index(packet, "places")
    cities = _index(packet, "cities")
    lines = [f"# {packet.get('title', '')}", "", "## 行程规划", ""]
    for position, day in enumerate(packet.get("days", []), start=1):
        lines.extend(_notion_day(day, position, places, cities))
        lines.extend(_route_lines(day, "notion"))
    lines.extend(_trip_extras(packet, "notion"))
    lines.extend(_notion_tips(packet))
    resources = packet.get("platform_resources", {}).get("notion", {})
    lines.extend(["## 地点收集", ""])
    if resources.get("place_database_url"):
        lines.extend([f"[打开地点画廊数据库]({resources['place_database_url']})", ""])
    lines.extend(["## check List", ""] + _notion_checklist(packet))
    lines.extend(["## 支出", ""])
    if resources.get("expense_database_url"):
        lines.extend([f"[打开支出表格数据库]({resources['expense_database_url']})", ""])
    return "\n".join(lines).rstrip() + "\n"


def _xml_text(tag: str, text: str, **attrs: str) -> str:
    attr_text = "".join(f' {key.replace("_", "-")}="{html_escape(str(value), quote=True)}"' for key, value in attrs.items())
    return f"<{tag}{attr_text}>{html_escape(text)}</{tag}>"


def _feishu_checklist(packet: dict[str, Any]) -> list[str]:
    checklist = packet.get("checklist", {})
    lines: list[str] = []
    note = _checklist_note(packet)
    if note:
        lines.append("  " + _xml_text("paragraph", note))
    for row_number, row in enumerate(CHECKLIST_ROWS, start=1):
        lines.append(f'  <grid columns="{len(row)}" data-checklist-row="{row_number}">')
        for key, label in row:
            lines.append("    <column>")
            lines.append("      " + _xml_text("heading", label, level="3"))
            for item in checklist.get(key, []) or [""]:
                lines.append(_check(item, "feishu"))
            lines.append("    </column>")
        lines.append("  </grid>")
    return lines


def render_feishu(packet: dict[str, Any]) -> str:
    places = _index(packet, "places")
    cities = _index(packet, "cities")
    resources = packet.get("platform_resources", {}).get("feishu", {})
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<doc data-template="travel-plan-v2">', "  " + _xml_text("heading", str(packet.get("title") or ""), level="1"), "  " + _xml_text("heading", "行程规划", level="2")]
    for position, day in enumerate(packet.get("days", []), start=1):
        day_id = str(day.get("id") or f"DAY{position:02d}")
        lines.extend(
            [
                f'  <grid columns="7,3" data-day="{html_escape(day_id, quote=True)}">',
                f'    <column data-zone="timeline" data-day="{html_escape(day_id, quote=True)}">',
                "      " + _xml_text(
                    "heading",
                    day_date_label(day, position),
                    level="3",
                    background_color="light-yellow",
                ),
            ]
        )
        for event in reader_events(day):
            lines.append("      " + _xml_text("paragraph", render_event(event, places), event_id=str(event.get("id") or "")))
        lines.extend(
            [
                "    </column>",
                f'    <column data-zone="sidebar" data-day="{html_escape(day_id, quote=True)}">',
                "      " + _xml_text(
                    "heading",
                    weather_text(day, cities),
                    level="3",
                    background_color="light-blue",
                ),
            ]
        )
        lines.extend(_sidebar_lines(day, places, "feishu"))
        lines.extend(["    </column>", "  </grid>"])
        lines.extend(_route_lines(day, "feishu"))
    lines.extend(_trip_extras(packet, "feishu"))

    lines.append('  <callout emoji="💡" background-color="light-yellow" border-color="yellow">')
    lines.append("    " + _xml_text("heading", "Tips", level="2"))
    for heading, values in _tips_blocks(packet):
        lines.append("    " + _xml_text("heading", heading, level="3"))
        for value in values:
            tag = "paragraph" if heading == "总体路线" else "bullet"
            lines.append("    " + _xml_text(tag, value))
    lines.append("  </callout>")

    lines.append("  " + _xml_text("heading", "地点收集", level="2"))
    place_url = resources.get("place_view_url") or resources.get("base_url")
    if place_url:
        lines.append("  " + _xml_text("a", "打开地点收集画廊视图", href=str(place_url), data_resource="place-base-view"))
    else:
        lines.append("  " + _xml_text("paragraph", "", data_publish_marker="FEISHU_PLACE_BASE_VIEW"))
    lines.append("  " + _xml_text("heading", "check List", level="2"))
    lines.extend(_feishu_checklist(packet))
    lines.append("  " + _xml_text("heading", "支出", level="2"))
    expense_url = resources.get("expense_view_url") or resources.get("base_url")
    if expense_url:
        lines.append("  " + _xml_text("a", "打开支出表格视图", href=str(expense_url), data_resource="expense-base-view"))
    else:
        lines.append("  " + _xml_text("paragraph", "", data_publish_marker="FEISHU_EXPENSE_BASE_VIEW"))
    lines.append("  " + _xml_text("meta", semantic_hash(packet), name="travel-semantic-sha256"))
    lines.append("</doc>")
    return "\n".join(lines) + "\n"


def render(packet: dict[str, Any], platform: str) -> str:
    if platform == "local":
        return render_local(packet)
    if platform == "notion":
        return render_notion(packet)
    if platform == "feishu":
        return render_feishu(packet)
    raise ValueError(f"不支持的平台：{platform}")


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(content)
        temporary = Path(handle.name)
    temporary.replace(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="从 work-packet v6 渲染旅行文档")
    parser.add_argument("packet", type=Path)
    parser.add_argument("--platform", choices=("local", "notion", "feishu"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    packet = load_packet(args.packet)
    write_atomic(args.output, render(packet, args.platform))
    print(str(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
