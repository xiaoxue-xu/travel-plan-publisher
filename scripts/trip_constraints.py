"""Check who can be where, and render only the useful parts of trip alternatives."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import isfinite
import re

MODE_KINDS = {"高铁": "train", "火车": "train", "动车": "train", "飞机": "flight",
              "航班": "flight", "自驾": "self_drive", "开车": "self_drive", "轮渡": "ferry"}


def _rows(value):
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _number(value):
    return (type(value) is int or type(value) is float and isfinite(value)) and value >= 0


def _minutes(value):
    return type(value) is int and 0 < value < 1440 * 2


def _duration(minutes):
    hours, rest = divmod(minutes, 60)
    return (f"{hours}小时" if hours else "") + (f"{rest}分钟" if rest else "")


def drive_note(event):
    """Each stop occupies one elapsed interval, even when it serves several needs."""
    drive = event.get("drive")
    if not isinstance(drive, dict) or not _minutes(drive.get("navigation_minutes")):
        return ""
    distance = drive.get("distance_km")
    prefix = f"全程{distance}公里，" if _number(distance) else ""
    parts = [prefix + "开车约" + _duration(drive["navigation_minutes"])]
    for stop in _rows(drive.get("stops")):
        if _minutes(stop.get("minutes")) and _text(stop.get("name")) and _text(stop.get("purpose")):
            parts.append(f"在{stop['name']}停{_duration(stop['minutes'])}{stop['purpose']}")
    return "，".join(parts)


def _check_drive(event, elapsed, path, report):
    drive = event.get("drive")
    if event.get("kind", "transit") != "transit" or not isinstance(drive, dict):
        report.error(path, "drive 只用于自驾移动段，填写导航用时和途中停留")
        return
    minutes = drive.get("navigation_minutes")
    if not _minutes(minutes):
        report.error(path, "navigation_minutes 填纯行驶分钟数")
        return
    if "distance_km" in drive and not (_number(drive["distance_km"]) and drive["distance_km"] > 0):
        report.error(path, "distance_km 填实际行车公里数")
    stops = _rows(drive.get("stops"))
    if stops != drive.get("stops"):
        report.error(path, "stops 逐站填写，直达时填空数组")
    for stop in stops:
        if not (_text(stop.get("name")) and _text(stop.get("purpose")) and _minutes(stop.get("minutes"))):
            report.error(path, "每站写清地点、停留分钟数和要做的事")
            continue
        minutes += stop["minutes"]
    if elapsed < minutes:
        report.error(path, f"行驶和停留至少需要{_duration(minutes)}，到达时间排早了")


def _amount(low, high, currency):
    def price(value):
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text

    span = price(low) if low == high else f"{price(low)}–{price(high)}"
    return span + ("元" if currency == "CNY" else f" {currency}")


def _budget_lines(option):
    items = []
    low = high = Decimal(0)
    currency = option.get("currency", "CNY")
    for row in _rows(option.get("budget")):
        amount = row.get("amount")
        ceiling = row.get("amount_max", amount)
        if _number(amount) and _number(ceiling):
            part_low, part_high = Decimal(str(amount)), Decimal(str(ceiling))
            low += part_low
            high += part_high
            items.append(f"{row.get('item', '')}{_amount(part_low, part_high, currency)}")
    if items:
        yield f"预算约{_amount(low, high, currency)}：" + "、".join(items)


def _clock(step, field, offset):
    return ("次日" if offset else "") + str(step.get(field) or "")


def option_sections(packet) -> list[tuple[str, list[str]]]:
    """One fold per alternative. The main route and expense ledger stay unchanged."""
    trip = packet.get("trip")
    if not isinstance(trip, dict):
        return []
    labels = {str(day.get("id")): str(day.get("date") or "")[5:].replace("-", ".") or f"第{i}天"
              for i, day in enumerate(_rows(packet.get("days")), 1)}
    result = []
    for option in _rows(trip.get("transport_options")):
        lines = [option.get("when"), option.get("reference")]
        for day in _rows(option.get("days")):
            lines.append(labels.get(str(day.get("day_id"))))
            for step in _rows(day.get("steps")):
                start = _clock(step, "start_time", step.get("start_day_offset"))
                end = _clock(step, "arrival_time", step.get("arrival_day_offset"))
                line = f"{start}–{end} {step.get('text', '')}"
                note = drive_note(step)
                if note:
                    line = line.rstrip("。") + "。" + note
                lines.append(line)
        lines.append(option.get("luggage"))
        lines.extend(_budget_lines(option))
        result.append((str(option.get("name") or ""), [x for x in lines if _text(x)]))
    return result


def _instant(value, path, report):
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo:
            return dt
    except ValueError:
        pass
    report.error(path, "请填写含时区的日期时间")
    return None


def _check_window(window, start, end, path, report):
    lower, upper = window
    if lower and start < lower:
        report.error(path, f"早于最早出发时间 {lower:%m.%d %H:%M}")
    if upper and end > upper:
        report.error(path, f"晚于最迟抵达时间 {upper:%m.%d %H:%M}")


def _members(row, field, default, path, report):
    if field not in row:
        return set(default)
    values = row[field]
    if not isinstance(values, list) or not values or not all(map(_text, values)):
        report.error(path, f"{field} 至少要写一位旅行者的 ID")
        return set()
    if len(set(values)) != len(values) or not set(values) <= set(default):
        report.error(path, f"{field} 中有重复或不在本段的旅行者")
    return set(values) & set(default)


def _time(base, row, field, offset, path, report):
    value = row.get(field)
    if not _text(value) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        report.error(path, f"{field} 请用 HH:MM")
        return None
    if type(offset) is not int or offset not in (0, 1):
        report.error(path, f"{field} 的跨日偏移只能是 0 或 1")
        return None
    return base + timedelta(days=offset, hours=int(value[:2]), minutes=int(value[3:]))


def _span(row, base, path, report, alternative):
    start = _time(base, row, "start_time", row.get("start_day_offset", 0), path, report)
    if not start:
        return None
    if row.get("kind") == "onsite" and not alternative:
        duration = row.get("duration_minutes", 0)
        if duration != 0 and not _minutes(duration):
            report.error(path, "duration_minutes 填活动的分钟数")
            return None
        end = start + timedelta(minutes=duration)
    else:
        end = _time(base, row, "arrival_time", row.get("arrival_day_offset", 0), path, report)
        if end is None or end < start:
            report.error(path, "到达时间早于出发时间，跨夜时必须设 arrival_day_offset=1")
            return None
    if "drive" in row:
        _check_drive(row, (end - start) // timedelta(minutes=1), path + ".drive", report)
    return start, end


def _bookings(trip, people, windows, limits, report):
    booked = {}
    for row in _rows(trip.get("transport_bookings")):
        key = row.get("id")
        if not _text(key) or row.get("status") == "cancelled":
            continue
        path = f"trip.transport_bookings[{key}]"
        members = _members(row, "traveler_ids", people, path, report)
        start = _instant(row.get("depart_at"), path, report)
        end = _instant(row.get("arrive_at"), path, report)
        if not start or not end:
            continue
        # A rental contract covers use of the car, not an uninterrupted journey.
        fixed = row.get("status") in ("booked", "completed") and row.get("kind") != "rental_car"
        if fixed:
            _check_window(limits, start, end, path, report)
            for person in sorted(members):
                _check_window(windows[person], start, end, path, report)
            for other, a, b, group, committed in booked.values():
                if not committed or not members & group:
                    continue
                if start < b and a < end:
                    report.error(path, f"同一旅行者的已订交通与 {other['id']} 时间冲突")
                elif start == b or a == end:
                    first, second = (other, row) if start == b else (row, other)
                    if first.get("arrival_city_id") != second.get("departure_city_id"):
                        report.error(path, "两段已订交通时间相接，但到达和出发城市不同")
        booked[key] = (row, start, end, members, fixed)
    return booked


def _check_ticket(row, start, end, members, bookings, path, report):
    ref = row.get("booking_ref")
    if ref is not None and (not _text(ref) or ref not in bookings):
        report.error(path, "booking_ref 应指向有效的交通预订")
    for key, (booking, a, b, group, fixed) in bookings.items():
        if key != ref and not (fixed and members & group and start < b and (end > a or start >= a)):
            continue
        # A booked leg can also appear on the timeline. Do not count it twice.
        mode = str(row.get("transport_mode"))
        same = (ref in (None, key) and row.get("kind", "transit") == "transit"
                and (start, end) == (a, b) and members <= group
                and MODE_KINDS.get(mode, booking.get("kind")) == booking.get("kind"))
        for field in ("service_number", "departure_city_id", "arrival_city_id"):
            if row.get(field) and booking.get(field) and row[field] != booking[field]:
                same = False
        if not same:
            report.error(path, f"行程与交通预订 {key} 的人员、时间或班次冲突")


def _check_route(groups, people, windows, limits, bookings, report, alternative=False):
    previous = {}
    for path, base, rows in groups:
        for index, row in enumerate(rows):
            loc = f"{path}[{row.get('id', index)}]"
            members = _members(row, "traveler_ids", people, loc, report)
            if "driver_ids" in row:
                drivers = _members(row, "driver_ids", members, loc, report)
                if any(people[p].get("can_drive") is False for p in drivers):
                    report.error(loc, "驾驶人中有不能开车的旅行者")
            elif (("drive" in row or row.get("transport_mode") in ("自驾", "开车"))
                  and any("can_drive" in people[p] for p in members)):
                report.error(loc, "请用 driver_ids 写明这一段由谁开车")
            span = _span(row, base, loc, report, alternative)
            if not span:
                continue
            start, end = span
            if any(p in previous and start < previous[p] for p in members):
                report.error(loc, "按 sort_order/id 排序后时间倒序或与上一移动事件重叠")
            for person in sorted(members):
                previous[person] = max(previous.get(person, end), end)
                _check_window(windows[person], start, end, f"{loc}.{person}", report)
            _check_window(limits, start, end, loc, report)
            _check_ticket(row, start, end, members, bookings, loc, report)


def _alternatives(trip, dates, report):
    options = _rows(trip.get("transport_options"))
    if options != trip.get("transport_options", []):
        report.error("trip.transport_options", "请逐项填写交通方案")
    names = set()
    for i, option in enumerate(options):
        path = f"trip.transport_options[{i}]"
        for field in ("name", "when", "luggage"):
            if not _text(option.get(field)):
                report.error(path, f"交通方案需写清 {field}")
        name = str(option.get("name"))
        if name in names:
            report.error(path, "请为不同交通方案分别命名")
        names.add(name)
        if option.get("status") == "reference" and not _text(option.get("reference")):
            report.error(path, "参考班次请写明查询日期和开售后要核对的内容")
        budget = _rows(option.get("budget"))
        if not budget or budget != option.get("budget"):
            report.error(path, "请单独列出这套方案的预算")
        if not re.fullmatch("[A-Z]{3}", str(option.get("currency", "CNY"))):
            report.error(path, "currency 填三位大写币种代码")
        for row in budget:
            low = row.get("amount")
            high = row.get("amount_max", low)
            if not (_text(row.get("item")) and _number(low) and _number(high) and high >= low):
                report.error(path, "每笔预算要有项目和非负金额，区间按低价到高价填写")
        days = _rows(option.get("days"))
        if days != option.get("days") or [d.get("day_id") for d in days] != list(dates):
            report.error(path, "备选路线按行程顺序覆盖每一天")
            continue
        groups = []
        for day in days:
            steps = _rows(day.get("steps"))
            if not steps or steps != day.get("steps") or any(not _text(s.get("text")) for s in steps):
                report.error(path, "每天都要有具体走法，写清起点、交通和到达后的安排")
            day_id = day["day_id"]
            groups.append((f"{path}.days[{day_id}].steps", dates[day_id], steps))
        yield groups


def validate_constraints(packet, report):
    """Compare each person's own timeline, independently for every alternative."""
    trip = packet.get("trip")
    if not isinstance(trip, dict):
        return
    people = {p["id"]: p for p in _rows(trip.get("travelers")) if _text(p.get("id"))}
    if not people:  # Older packets recorded only the party size.
        people = {"group": {}}
    windows = {}
    for key, person in people.items():
        path = f"trip.travelers[{key}]"
        if "can_drive" in person and type(person["can_drive"]) is not bool:
            report.error(path, "can_drive 填 true 或 false")
        join = _instant(person.get("join_at"), path + ".join_at", report)
        leave = _instant(person.get("leave_at"), path + ".leave_at", report)
        if join and leave and leave < join:
            report.error(path, "离队时间早于加入时间")
        windows[key] = (join, leave)
    first, last, earliest, latest = (
        _instant(trip.get(key), f"trip.{key}", report)
        for key in ("start_at", "end_at", "earliest_start_at", "latest_end_at")
    )
    if (first and last and last < first) or (earliest and latest and latest < earliest):
        report.error("trip", "行程结束时间早于出发时间")
    if (first and earliest and first < earliest) or (last and latest and last > latest):
        report.error("trip", "主行程起止时间超出用户给出的时间范围")
    limits = (first or earliest, last or latest)
    bookings = _bookings(trip, people, windows, limits, report)
    anchor = (first or earliest or last or latest
              or next((t for pair in windows.values() for t in pair if t), None)
              or next((b[1] for b in bookings.values()), None))
    tz = anchor.tzinfo if anchor else timezone.utc
    days = _rows(packet.get("days"))
    dates = {}
    main = []
    for i, day in enumerate(days):
        key = day.get("id")
        if not _text(key):
            continue
        try:
            dt = datetime.fromisoformat(str(day.get("date"))).replace(tzinfo=tz)
        except ValueError:
            # Relative days still support cross-midnight checks without inventing a travel date.
            dt = datetime(2000, 1, 1, tzinfo=tz) + timedelta(days=i)
            if first or earliest:
                dt = (first or earliest).replace(hour=0, minute=0, second=0) + timedelta(days=i)
            elif last or latest:
                dt = (last or latest).replace(hour=0, minute=0, second=0) - timedelta(days=len(days)-1-i)
        dates[key] = dt
        events = sorted(_rows(day.get("timeline")), key=lambda e: (e.get("sort_order", 10**9), str(e.get("id"))))
        main.append((f"days[{key}].timeline", dt, events))
    _check_route(main, people, windows, limits, bookings, report)
    for groups in _alternatives(trip, dates, report):
        _check_route(groups, people, windows, (earliest, latest), bookings, report, alternative=True)
