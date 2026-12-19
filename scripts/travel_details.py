"""Shared reader fields: one meal, task and gallery model for each platform."""
import re
from urllib.parse import urlparse

MEAL_LABEL = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "supper": "夜宵"}
FOOD = {"美食", "餐厅"}
PLACE_FIELDS = (
    ("推荐程度", "recommendation", "select"),
    ("适合时段", "best_time", "rich_text"),
    ("建议耗时", "suggested_duration", "rich_text"),
    ("核心体验", "core_experience", "rich_text"),
    ("导航", "navigation_url", "url"),
)
RATINGS = ("优先体验", "值得考虑", "顺路体验")


def active_fields(rows):
    return [(label, key, kind) for label, key, kind in PLACE_FIELDS if any(row.get(key) for row in rows)]


def task(value):
    return (value["text"], value.get("checked", False)) if isinstance(value, dict) else (str(value), False)


def resolved_meals(day, places, report=None):
    """Preserve explicit non-store meals; infer only unambiguous on-site stops."""
    raw = day.get("sidebar", {}).get("meals", [])
    result = [item for item in raw if isinstance(item, dict)]
    inferred = {}
    for event in day.get("timeline", []):
        if not isinstance(event, dict):
            continue
        ref = event.get("place_ref")
        kind = event.get("meal_type")
        loc = f"days[{day.get('id')}].timeline[{event.get('id')}].meal_type"
        if kind and (kind not in MEAL_LABEL or not ref):
            if report:
                report.error(loc, "就餐事件需要有效餐次和门店")
            continue
        if not kind and places.get(ref, {}).get("category") in FOOD:
            action = str(event.get("activity", "")).strip()
            kind = next((key for key, label in MEAL_LABEL.items() if re.fullmatch(
                rf"(?:提前|错峰|享用|吃|用|稍晚|晚|早)?{label}(?:[，。；（(、： ].*)?", action)), None)
        if kind:
            inferred.setdefault(kind, set()).add(ref)
    for kind, refs in inferred.items():
        explicit = [item for item in result if item.get("meal_type") == kind]
        if explicit:
            if not any(item.get("place_ref") in refs for item in explicit) and report:
                report.error(f"days[{day.get('id')}].sidebar.meals", f"{MEAL_LABEL[kind]}和时间线里的店名不同")
        elif len(refs) == 1:
            result.append({"meal_type": kind, "place_ref": next(iter(refs))})
        elif report:
            report.error(f"days[{day.get('id')}].sidebar.meals", f"{MEAL_LABEL[kind]}有多站，请指定主店，其余写在 note 里")
    return result


def validate_details(packet, report):
    groups = dict(packet["checklist"]) if isinstance(packet.get("checklist"), dict) else {}
    for day in packet.get("days", []):
        if isinstance(day, dict):
            groups[f"days[{day.get('id')}].daily_tasks"] = day.get("daily_tasks", [])
    for group, values in groups.items():
        if not isinstance(values, list):
            if group.endswith("daily_tasks"):
                report.error(group, "当天要做使用列表")
            continue
        for i, val in enumerate(values):
            item = val if isinstance(val, dict) else {"text": val}
            if (not isinstance(item.get("text"), str) or not item["text"].strip()
                    or "\n" in item["text"] or not isinstance(item.get("checked", False), bool)):
                report.error(f"{group}[{i}]", "每项需要单行文字和布尔勾选状态")
    db = packet.get("places_database")
    if not isinstance(db, dict) or not isinstance(db.get("records"), list):
        return
    if not isinstance(db.get("group_views", False), bool):
        report.error("places_database.group_views", "是否生成分类视图用布尔值表示")
    for row in db["records"]:
        if not isinstance(row, dict):
            continue
        for _, key, kind in PLACE_FIELDS:
            value = row.get(key)
            if value is None or value == "":
                continue
            if (not isinstance(value, str) or (kind == "select" and value not in RATINGS)
                    or (kind == "url" and (not value.startswith("https://") or not urlparse(value).hostname))):
                report.error(f"places[{row.get('id')}].{key}", "请检查地点字段的类型、选项或导航地址")
