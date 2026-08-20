#!/usr/bin/env python3
"""Resolve Chinese city-level weather codes and fetch D0-D39 forecasts.

The packaged city-code catalog is an offline resolver. Forecast facts come from
China Weather's 40-day product; the calendar endpoint is only the machine-
readable representation used by that page.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable


ASSET_PATH = Path(__file__).resolve().parent.parent / "assets" / "china-weather-city-codes.json"
MUNICIPALITIES = {"北京", "天津", "上海", "重庆"}
PROVINCE_SUFFIXES = (
    "壮族自治区",
    "回族自治区",
    "维吾尔自治区",
    "自治区",
    "特别行政区",
    "省",
    "市",
)
CITY_SUFFIXES = (
    "自治州",
    "地区",
    "盟",
    "市",
    "区",
    "县",
)


class WeatherLookupError(RuntimeError):
    """User-actionable resolver or fetch error."""


def _strip_suffix(value: str, suffixes: Iterable[str]) -> str:
    value = re.sub(r"\s+", "", value or "")
    changed = True
    while value and changed:
        changed = False
        for suffix in suffixes:
            if value.endswith(suffix) and len(value) > len(suffix):
                value = value[: -len(suffix)]
                changed = True
                break
    return value


def normalize_province(value: str | None) -> str:
    return _strip_suffix(value or "", PROVINCE_SUFFIXES)


def normalize_city(value: str) -> str:
    return _strip_suffix(value, CITY_SUFFIXES)


def load_entries(path: Path = ASSET_PATH) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    entries: list[dict[str, str]] = []
    for province_block in raw.get("城市代码", []):
        province = province_block["省"]
        for city in province_block.get("市", []):
            entries.append(
                {
                    "province": province,
                    "province_normalized": normalize_province(province),
                    "city": city["市名"],
                    "city_normalized": normalize_city(city["市名"]),
                    "code": city["编码"],
                }
            )
    return entries


def _municipality_from_query(city: str, province: str | None) -> str | None:
    city_norm = normalize_city(city)
    province_norm = normalize_province(province)
    for municipality in MUNICIPALITIES:
        if province_norm == municipality or city_norm.startswith(municipality):
            return municipality
    return None


def resolve_city(city: str, province: str | None = None, path: Path = ASSET_PATH) -> dict[str, str]:
    entries = load_entries(path)
    city_norm = normalize_city(city)
    province_norm = normalize_province(province)
    if not city_norm:
        raise WeatherLookupError("城市不能为空")

    municipality = _municipality_from_query(city, province)
    if municipality:
        for entry in entries:
            if (
                entry["province_normalized"] == municipality
                and entry["city_normalized"] == municipality
            ):
                return _public_entry(entry, matched_by="municipality")

    candidates = entries
    if province_norm:
        candidates = [e for e in candidates if e["province_normalized"] == province_norm]
        if not candidates:
            raise WeatherLookupError(f"城市代码库中找不到省份：{province}")

    exact = [e for e in candidates if e["city_normalized"] == city_norm]
    if len(exact) == 1:
        return _public_entry(exact[0], matched_by="exact")
    if len(exact) > 1:
        raise WeatherLookupError(_ambiguity_message(city, exact))

    # Accept a city-level parent in inputs such as "杭州淳安县". Prefer the
    # longest match so a short name cannot shadow a more specific city name.
    contained = [
        e
        for e in candidates
        if len(e["city_normalized"]) >= 2
        and (
            city_norm.startswith(e["city_normalized"])
            or e["city_normalized"] in city_norm
        )
    ]
    if contained:
        longest = max(len(e["city_normalized"]) for e in contained)
        best = [e for e in contained if len(e["city_normalized"]) == longest]
        if len(best) == 1:
            return _public_entry(best[0], matched_by="city_parent")
        raise WeatherLookupError(_ambiguity_message(city, best))

    raise WeatherLookupError(f"城市代码库中找不到：{city}")


def _public_entry(entry: dict[str, str], matched_by: str) -> dict[str, str]:
    return {
        "province": entry["province"],
        "city": entry["city"],
        "display_name": entry["city_normalized"],
        "code": entry["code"],
        "matched_by": matched_by,
    }


def _ambiguity_message(city: str, entries: list[dict[str, str]]) -> str:
    options = "、".join(f"{e['province']}{e['city']}({e['code']})" for e in entries)
    return f"城市名“{city}”有多个候选，请补充省份：{options}"


def weather_emoji(condition: str | None) -> str:
    text = condition or ""
    rules = (
        (("雷暴", "雷阵雨", "雷"), "⛈️"),
        (("暴雪", "大雪", "中雪", "小雪", "雨夹雪", "雪"), "🌨️"),
        (("暴雨", "大雨", "中雨", "小雨", "阵雨", "雨"), "🌧️"),
        (("雾", "霾", "沙尘", "扬沙"), "🌫️"),
        (("阴", "多云"), "☁️"),
        (("晴",), "☀️"),
    )
    for keywords, emoji in rules:
        if any(keyword in text for keyword in keywords):
            return emoji
    return ""


def _parse_calendar_payload(raw: str) -> list[dict[str, Any]]:
    match = re.search(r"var\s+fc40\s*=\s*(\[.*\])\s*;?\s*$", raw, re.S)
    if not match:
        raise WeatherLookupError("中国天气网返回了无法识别的数据")
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise WeatherLookupError("中国天气网预报数据不是有效 JSON") from exc
    if not isinstance(payload, list):
        raise WeatherLookupError("中国天气网预报数据结构异常")
    return payload


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return None


def fetch_forecast(
    city: str,
    target_date: dt.date,
    province: str | None = None,
    queried_on: dt.date | None = None,
    timeout: float = 15.0,
    path: Path = ASSET_PATH,
) -> dict[str, Any]:
    queried_on = queried_on or dt.date.today()
    resolved = resolve_city(city, province, path)
    delta = (target_date - queried_on).days
    source_url = f"https://www.weather.com.cn/weather40d/{resolved['code']}.shtml"
    base: dict[str, Any] = {
        **resolved,
        "queried_on": queried_on.isoformat(),
        "forecast_for": target_date.isoformat(),
        "source_url": source_url,
    }
    if delta < 0:
        return {**base, "status": "omitted_past_date"}
    if delta > 39:
        return {**base, "status": "omitted_out_of_range"}

    data_url = (
        "https://d1.weather.com.cn/calendar_new/"
        f"{target_date.year}/{resolved['code']}_{target_date:%Y%m}.html"
    )
    request = urllib.request.Request(
        data_url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; travel-plan-publisher/2.0)",
            "Referer": source_url,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise WeatherLookupError(f"获取中国天气网预报失败：{exc}") from exc

    rows = _parse_calendar_payload(raw)
    date_key = target_date.strftime("%Y%m%d")
    row = next((item for item in rows if str(item.get("date")) == date_key), None)
    if not row:
        return {**base, "status": "unavailable"}
    low = _as_int(row.get("min"))
    high = _as_int(row.get("max"))
    if low is None or high is None:
        return {**base, "status": "unavailable"}
    if low > high:
        low, high = high, low
    condition = str(row.get("w1") or "").strip()
    return {
        **base,
        "status": "available",
        "condition": condition or None,
        "emoji": weather_emoji(condition),
        "low_c": low,
        "high_c": high,
        "trend": 15 <= delta <= 39,
    }


def _date(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("日期必须为 YYYY-MM-DD") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="解析城市代码并查询城市级 40 日天气")
    parser.add_argument("--catalog", type=Path, default=ASSET_PATH, help="城市代码 JSON")
    subparsers = parser.add_subparsers(dest="command", required=True)

    resolve_parser = subparsers.add_parser("resolve", help="解析城市代码")
    resolve_parser.add_argument("--city", required=True)
    resolve_parser.add_argument("--province")

    fetch_parser = subparsers.add_parser("fetch", help="获取指定日期天气")
    fetch_parser.add_argument("--city", required=True)
    fetch_parser.add_argument("--province")
    fetch_parser.add_argument("--date", required=True, type=_date)
    fetch_parser.add_argument("--queried-on", type=_date)
    fetch_parser.add_argument("--timeout", type=float, default=15.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            result = resolve_city(args.city, args.province, args.catalog)
        else:
            result = fetch_forecast(
                args.city,
                args.date,
                args.province,
                args.queried_on,
                args.timeout,
                args.catalog,
            )
    except WeatherLookupError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
