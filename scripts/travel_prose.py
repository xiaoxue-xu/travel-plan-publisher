"""Check only what travellers read. Keep source facts, IDs and URLs intact."""

from __future__ import annotations

from html import unescape
import re
from typing import Any


# Codes are ambiguous: C101 could be a train, an exit, a road or an actual
# contingency. Require a planning instruction, not just letters and digits.
_CODE = (
    r"(?:C|DEC|EV|DC|DAY|D|P|E)[-_]?\d{2,}"
    r"(?![A-Z0-9]|\s*(?:次|线|路|号|列车|班车|国道|省道|县道|乡道|公路|航班|客机|出口|入口|"
    r"登机口|检票口|车厢|站台|车位|房间|停车场|设备|相机|航站楼|动车|高铁))"
)
_INSTRUCTION = re.compile(
    rf"(?:执行|触发|启用预案|切换至?|切换到|参见|详见|预案|应急方案|决策编号|证据编号|备选方案)"
    rf"\s*[：:→#（(\[]?\s*{_CODE}|按\s*{_CODE}\s*(?:执行|处理|方案|预案)|"
    rf"(?<![A-Z0-9]){_CODE}\s*(?:预案|方案|触发条件)",
    re.I,
)
_INTERNAL = re.compile(
    r"(?:DAY_CARD|TIMELINE|SIDEBAR)_(?:START|END)|TRAVEL_SEMANTIC_SHA256|"
    r"(?<![a-z0-9_])(?:work[-_]packet(?:\.json)?|place_ref|evidence_ids?|decision_ids?|contingency_id|"
    r"discovery_claim_ids?|planning_role|reader_events|schema_version|sort_order|asset_ref)(?![a-z0-9_])|"
    r"(?:按|根据|遵循)(?:本|该|当前)?\s*(?:技能|skill)\s*(?:的)?(?:规则|规范|要求)|"
    r"发布阶段在此(?:插入|创建)|不复制静态表格|天气栏(?:按|只|仅)|(?:天气|预报).{0,18}(?:D0[–—~-]D39|D40|城市链)|"
    r"(?:根据|按照|已按)(?:用户|你|您)(?:的)?(?:要求|偏好|反馈|指示)(?:生成|修改|调整|更新|优化|补充|安排)|"
    r"(?:本次|此次)(?:仅|只)?更新(?:了)?(?:工作包|行程正文|数据库|字段)",
    re.I,
)
_ROBOT = re.compile(
    r"硬(?:离店|离场|离开|结账|出发|返程|截止)|计划腿|(?:行程|时间|体验|返程)硬边界|"
    r"完成(?:早|午|晚)餐闭环|(?:无需额外说明的规划者决策|按行程时间线执行)|"
    r"(?:作为|我\s*是)\s*(?:一个|一名)?\s*(?:AI|人工智能)\s*(?:助手|模型|语言模型)|"
    r"(?:本人|本助手|本行程|本攻略|本规划|本平台|我方)不承担.{0,8}(?:责任|后果)"
)
_REVIEW = re.compile(
    r"仅供参考|仅作参考|一切以.{0,12}为准|(?:最终|具体|实际)(?:情况)?以实际(?:情况)?为准|"
    r"视(?:实际|现场|具体)?情况(?:而定|灵活调整)|(?:根据|结合)(?:实际|当天|具体)情况灵活|"
    r"形成.{0,8}闭环|保住核心体验|保留核心体验|执行抓手|体验窗口|返程边界|已完成预约核验的|"
    r"建议(?:提前)?(?:电话|致电|自行)(?:核实|确认|核验)(?:一下)?(?:营业时间|是否营业)"
)


def _check(text: str, location: str, report: Any) -> None:
    # Preserve Markdown link labels and image captions, ignore link targets.
    text = re.sub(r"\]\([^)\n]*\)", "]", unescape(text))
    text = re.sub(r"https?://[^\s<>，。；）]+", "", text)
    text = re.sub(r"[*\x60\u200b\ufeff]", "", text)
    if _INSTRUCTION.search(text):
        report.error(location, "把内部编号换成具体做法。备选安排写进 Tips，说明什么情况下改去哪儿。")
    if _INTERNAL.search(text):
        report.error(location, "正文混入了生成过程或内部字段。只写同行人需要知道的安排。")
    if _ROBOT.search(text):
        report.error(location, "换成日常说法，写清几点走、去哪儿、要做什么，保留必要的限制。")
    if _REVIEW.search(text):
        report.warn(location, "这句话会影响哪一步？写出具体条件和做法，保留有用的提醒和不确定性。")


# Explicit reader fields prevent internal evidence, booking IDs, profile notes,
# approval records and provider responses from being mistaken for public copy.
_FIELDS = (
    "title", "cities.*.name", "cities.*.itinerary_label", "cities.*.display_name",
    "days.*.label", "days.*.city_display_names.*", "days.*.sidebar.weather.observations.*.display_name",
    "days.*.timeline.*.origin", "days.*.timeline.*.destination", "days.*.timeline.*.transport_mode",
    "days.*.timeline.*.activity", "days.*.timeline.*.note", "days.*.daily_tasks.*",
    "days.*.timeline.*.drive.stops.*.name", "days.*.timeline.*.drive.stops.*.purpose",
    "days.*.sidebar.lodging.alternative.trigger", "days.*.sidebar.lodging.alternative.reason",
    "days.*.sidebar.meals.*.label", "days.*.sidebar.lodging.label",
    "days.*.sidebar.meals.*.note", "days.*.sidebar.meals.*.alternative.trigger",
    "days.*.sidebar.meals.*.alternative.reason", "decisions.*.decision", "decisions.*.reason",
    "decisions.*.tradeoff", "tips.overall_route", "tips.route_summary", "tips.notes.*",
    "tips.important_reminders.*", "tips.recheck_items.*", "tips.contingencies.*.trigger",
    "tips.contingencies.*.action", "tips.contingencies.*.reason", "checklist.*", "checklist.*.*",
    "expenses_database.records.*.item", "expenses_database.records.*.category",
) + tuple(
    f"trip.transport_options.*.{field}" for field in (
        "name", "when", "reference", "luggage", "budget.*.item", "currency",
        "days.*.steps.*.text", "days.*.steps.*.drive.stops.*.name",
        "days.*.steps.*.drive.stops.*.purpose",
    )
) + tuple(
    f"places_database.records.*.{field}" for field in (
        "name", "region", "category", "tags.*", "suitability_note", "guide_notes",
        "reservation.instruction", "parking_advice", "images.*.caption", "recommendation",
        "best_time", "suggested_duration", "core_experience",
    )
)


def validate_reader_copy(packet: dict[str, Any], report: Any) -> None:
    """Report exact source paths. Schema errors are handled by the packet validator."""
    def visit(node: Any, parts: list[str], location: str) -> None:
        if not parts:
            value = node.get("text") if isinstance(node, dict) else node
            if isinstance(value, str):
                _check(value, location, report)
            return
        key, *rest = parts
        if key == "*" and isinstance(node, (list, dict)):
            entries = enumerate(node) if isinstance(node, list) else node.items()
            for index, value in entries:
                visit(value, rest, f"{location}[{index}]")
        elif isinstance(node, dict) and key in node:
            visit(node[key], rest, f"{location}.{key}" if location else key)

    for field in _FIELDS:
        visit(packet, field.split("."), "")


def validate_visible_copy(text: str, report: Any) -> None:
    """Also catch manual edits in Markdown, Notion text and Feishu XML."""
    # A raw comment in local Markdown is invisible. A quoted &lt;!--...--&gt;
    # in the displayed body is visible and must go through the checks.
    for line_number, line in enumerate(text.splitlines(), start=1):
        visible = re.sub(r"<!--.*?-->|</?[A-Za-z][^>]*>", "", line)
        if visible.strip():
            _check(visible, f"document.line[{line_number}]", report)
