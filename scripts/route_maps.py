#!/usr/bin/env python3
"""Build optional AMap road previews, per-leg directions and a trip QR."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import zlib
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler

from materialize_image_assets import (
    MIME_EXTENSIONS, _write_json_atomic, inspect_image_bytes, inspect_image_file,
    resolve_asset_path,
)


class MapError(ValueError):
    """Safe to surface: never includes coordinates, API response or key."""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch(endpoint, params, key):
    query = urlencode({**params, "key": key}, safe=",;:|*")
    url = "https://restapi.amap.com/v3" + endpoint + "?" + query
    try:
        with build_opener(_NoRedirects()).open(url, timeout=18) as response:
            payload = response.read(16 * 1024 * 1024 + 1)
        if len(payload) > 16 * 1024 * 1024 or key.encode() in payload:
            raise MapError("高德响应异常")
        return payload
    except (OSError, ValueError):
        raise MapError("高德地图服务未返回可用结果") from None


def _digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _coord(p):
    return f"{p['lon']:.6f},{p['lat']:.6f}"


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _ordered_stops(day):
    route = day["route_map"]
    if not isinstance(route, dict) or route.get("coordinate_system") != "GCJ-02":
        raise MapError("请使用高德核验过的 GCJ-02 坐标")
    events = sorted(day["timeline"], key=lambda e: (e.get("sort_order", 10**9), e["id"]))
    index = {event["id"]: (i, event) for i, event in enumerate(events)}
    stops = route.get("stops")
    if not isinstance(stops, list) or len(stops) < 2:
        raise MapError("至少需要两个有序停靠点")
    last_position = -1
    for i, stop in enumerate(stops):
        if not isinstance(stop, dict) or stop.get("event_id") not in index:
            raise MapError("停靠点需要引用当天的行程事件")
        position, event = index[stop["event_id"]]
        endpoint = stop.get("endpoint", "destination")
        if endpoint == "origin" and i == 0 and event.get("kind") == "transit":
            name = event.get("origin_navigation_name") or event.get("origin")
            position -= 0.5
        elif endpoint == "destination":
            name = event.get("navigation_name") or event.get("destination")
        else:
            raise MapError("仅第一站可选用移动事件的起点")
        if position <= last_position or not name or stop.get("name") != name:
            raise MapError("停靠顺序或导航地点与日程不一致")
        if not isinstance(name, str) or re.search(r"[\n\r\x00<>\[\]]", name):
            raise MapError("导航地点请使用单行名称")
        if i and any(e.get("kind") == "transit"
                     for e in events[math.floor(last_position)+1:position]):
            raise MapError("请补上中间的移动事件，或选取连续的路段")
        last_position = position
        if not isinstance(stop.get("poi_id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", stop["poi_id"]):
            raise MapError("停靠点缺少有效的高德 POI ID")
        if not (_number(stop.get("lon")) and _number(stop.get("lat"))
                and -180 <= stop["lon"] <= 180 and -90 <= stop["lat"] <= 90):
            raise MapError("停靠点经纬度无效")
        if i:
            if _coord(stops[i-1]) == _coord(stop):
                raise MapError("相邻的同址活动可合并为一次地图停靠")
            if stop.get("mode") not in ("driving", "walking"):
                raise MapError("仅为驾车和步行路段生成道路图")
            mode = event.get("transport_mode") or ""
            if mode in ("自驾", "驾车", "打车", "网约车", "步行"):
                if stop["mode"] != ("walking" if mode == "步行" else "driving"):
                    raise MapError("导航交通方式与日程不符")
            if re.search(r"航班|飞机|高铁|火车|动车|地铁|轮渡|公交", mode):
                raise MapError("请只选取当天连续的驾车或步行路段")
    return stops


def _link(start, end):
    params = {"from": _coord(start) + "," + start["name"],
              "to": _coord(end) + "," + end["name"],
              "mode": "car" if end["mode"] == "driving" else "walk",
              "coordinate": "gaode", "callnative": 1, "src": "travel-plan-publisher"}
    return "https://uri.amap.com/navigation?" + urlencode(params, safe=",")


def _road(a, b, key):
    params = {"origin": _coord(a), "destination": _coord(b), "output": "JSON"}
    if b["mode"] == "driving":
        params.update(extensions="all", strategy="0")
    response = json.loads(_fetch("/direction/" + b["mode"], params, key))
    if str(response.get("status")) != "1":
        raise MapError("高德未返回道路")
    path = response["route"]["paths"][0]
    points = []
    for step in path["steps"]:
        for pair in step.get("polyline", "").split(";"):
            if not pair:
                continue
            x, y = map(float, pair.split(","))
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                raise MapError("高德道路坐标异常")
            if not points or points[-1] != (x, y):
                points.append((x, y))
    distance, duration = int(path["distance"]), int(path["duration"])
    if len(points) < 2 or min(distance, duration) <= 0:
        raise MapError("该路段缺少沿路轨迹或行驶时间")
    return points, distance, duration


def _simplify(points, tolerance):
    # Retain actual road vertices and both endpoints of every leg.
    x_scale = 111320 * math.cos(math.radians(points[0][1]))
    xy = [(x * x_scale, y * 111320) for x, y in points]
    keep = {0, len(points)-1}
    spans = [(0, len(points)-1)]
    while spans:
        first, last = spans.pop()
        ax, ay = xy[first]
        dx, dy = xy[last][0] - ax, xy[last][1] - ay
        length2 = dx * dx + dy * dy
        maximum, chosen = tolerance, None
        for i in range(first+1, last):
            u, v = xy[i][0] - ax, xy[i][1] - ay
            t = max(0, min(1, (u*dx + v*dy) / length2)) if length2 else 0
            distance = math.hypot(u - t*dx, v - t*dy)
            if distance > maximum:
                maximum, chosen = distance, i
        if chosen is not None:
            keep.add(chosen)
            spans.extend(((first, chosen), (chosen, last)))
    return [points[i] for i in sorted(keep)]


def _static(stops, roads, key):
    tolerance, paths = 1, roads
    while sum(map(len, paths)) > 225:
        paths = [_simplify(points, tolerance) for points in roads]
        tolerance *= 2
    groups = []
    for points in paths:
        if groups and groups[-1][-1] == points[0]:
            groups[-1].extend(points[1:])
        else:
            groups.append(list(points))
    if len(groups) > 4:
        raise MapError("道路折线超过单张静态图容量")
    numbers = {}
    for i, stop in enumerate(stops, 1):
        numbers.setdefault(_coord(stop), []).append(str(i))
    labels = [f"{'/'.join(indices)},0,1,16,0xFFFFFF,0x176B87:{coord}"
              for coord, indices in numbers.items()]
    params = {"size": "1024*768", "scale": "2", "traffic": "0", "labels": "|".join(labels),
              "paths": "|".join("7,0x087F8C,1,,:" + ";".join(f"{x:.6f},{y:.6f}" for x,y in group)
                                for group in groups)}
    blob = _fetch("/staticmap", params, key)
    info = inspect_image_bytes(blob)
    if info["width"] < 1024 or info["height"] < 768:
        raise MapError("静态图尺寸异常")
    return blob


def _save_image(root, prefix, data):
    info = inspect_image_bytes(data)
    ref = f"assets/routes/{prefix}-{info['sha256'][:20]}{MIME_EXTENSIONS[info['mime_type']]}"
    path = resolve_asset_path(root, ref)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
        tmp = Path(handle.name)
    tmp.replace(path)
    return {"asset_ref": ref, "asset": info}


def _signature(day):
    route = {k:v for k,v in day["route_map"].items() if k != "signature"}
    events = [{k:e.get(k) for k in ("id","sort_order","origin","destination","place_ref",
                                     "navigation_name","origin_navigation_name","transport_mode")}
              for e in day["timeline"]]
    return _digest([day["id"], day.get("date"), events, route])


def build_maps(packet, packet_root, *, online=False):
    """Prepare all maps in memory. No network access unless explicitly enabled."""
    key = os.environ.get("AMAP_MAPS_API_KEY", "").strip() if online else ""
    for day in packet["days"]:
        if "route_map" not in day:
            continue
        stops = _ordered_stops(day)
        legs = [{"mode":b["mode"], "navigation_url":_link(a,b), "distance_m":None, "duration_s":None}
                for a,b in zip(stops, stops[1:])]
        route = {"coordinate_system":"GCJ-02", "status":"links_only", "stops":stops, "legs":legs}
        if key and len(stops) <= 10:
            try:
                roads = [_road(a,b,key) for a,b in zip(stops, stops[1:])]
                blob = _static(stops, [r[0] for r in roads], key)
            except (KeyError, IndexError, AttributeError, ValueError, TypeError, OverflowError, OSError):
                pass  # Keep all verified destinations and links, no estimated geometry.
            else:
                route.update(_save_image(packet_root, "road", blob), status="ready")
                for leg, (_, metres, seconds) in zip(legs, roads):
                    leg.update(distance_m=metres, duration_s=seconds)
        day["route_map"] = route
        route["signature"] = _signature(day)
    previous = packet["trip"].get("amap_map")
    if previous and (not any("route_map" in day for day in packet["days"])
                     or previous.get("signature") != _personal_signature(packet, previous)):
        del packet["trip"]["amap_map"]
    return packet


def route_summary(day):
    route = day.get("route_map") or {}
    stops = route.get("stops", [])
    result = []
    for i, (a,b,leg) in enumerate(zip(stops, stops[1:], route.get("legs", [])), 1):
        mode = "步行" if leg["mode"] == "walking" else "驾车"
        label = f"{i} {a['name']} → {i+1} {b['name']} · {mode}"
        if route["status"] == "ready":
            metres = leg["distance_m"]
            distance = f"{metres} 米" if metres < 1000 else f"{metres / 1000:.1f} 公里"
            label += f" {distance}，约 {math.ceil(leg['duration_s']/60)} 分钟"
        result.append((label, leg["navigation_url"]))
    return result


def mcp_request(packet):
    lines = []
    for number, day in enumerate(packet["days"], 1):
        if "route_map" not in day:
            continue
        points = [{"name":p["name"], "poiId":p["poi_id"], "lon":p["lon"], "lat":p["lat"]}
                  for p in _ordered_stops(day)]
        title = day.get("date") or day.get("label") or f"第 {number} 天"
        lines.append({"title":title, "pointInfoList":points})
    if not lines:
        raise MapError("请先为需要地图的日期添加停靠点")
    return {"name":"maps_schema_personal_map",
            "arguments":{"orgName":packet["title"], "lineList":lines}}


def _personal_signature(packet, personal):
    return _digest([mcp_request(packet), personal["uri"], personal.get("asset")])


def _valid_uri(uri):
    return isinstance(uri, str) and re.fullmatch(
        r"amapuri://workInAmap/createWithToken\?polymericId=mcp_[A-Za-z0-9_-]{8,128}&from=MCP", uri)


def _qr_png(uri):
    """Encode qrcode's bordered matrix as a grayscale PNG, no Pillow or PyPNG."""
    import qrcode
    code = qrcode.QRCode(border=4)
    code.add_data(uri)
    code.make(fit=True)
    matrix = code.get_matrix()
    scale = 10
    size = len(matrix) * scale
    pixels = b"".join((b"\x00" + bytes(0 if bit else 255 for bit in row for _ in range(scale))) * scale
                      for row in matrix)

    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def attach_map(packet, packet_root, request, response):
    if request != mcp_request(packet):
        raise MapError("行程已改变，请用最新停靠点重新创建高德地图")
    result = response.get("result", response)
    if response.get("error") or result.get("isError"):
        raise MapError("高德未创建地图")
    uris = [c.get("text","").strip() for c in result.get("content",[]) if c.get("type") == "text"]
    if len(uris) != 1 or not _valid_uri(uris[0]):
        raise MapError("请使用高德 MCP 返回的完整地图入口")
    uri = uris[0]
    personal = {"uri":uri}
    try:
        personal.update(_save_image(packet_root, "qr", _qr_png(uri)))
    except ImportError:
        pass
    personal["signature"] = _personal_signature(packet, personal)
    packet["trip"]["amap_map"] = personal
    return packet


def _check_asset(record, root, prefix):
    meta = record["asset"]
    ext = MIME_EXTENSIONS[meta["mime_type"]]
    if (not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"])
            or record["asset_ref"] != f"assets/routes/{prefix}-{meta['sha256'][:20]}{ext}"
            or any(type(meta[k]) is not int or meta[k] <= 0 for k in ("width","height","bytes"))):
        raise MapError("路线图片路径或元数据不完整")
    if root is not None and inspect_image_file(resolve_asset_path(root, record["asset_ref"])) != meta:
        raise MapError("路线图片已改变")


def _check_day(day, root):
    stops = _ordered_stops(day)
    route = day["route_map"]
    if route["status"] not in ("ready", "links_only") or len(route["legs"]) != len(stops)-1:
        raise MapError("缺少路线状态或相邻停靠点之间的路段")
    ready = route["status"] == "ready"
    for a, b, leg in zip(stops, stops[1:], route["legs"]):
        if leg["navigation_url"] != _link(a,b) or leg["mode"] != b["mode"]:
            raise MapError("导航链接与停靠点不符")
        for k in ("distance_m","duration_s"):
            if (ready and (type(leg[k]) is not int or leg[k] <= 0)) or (not ready and leg[k] is not None):
                raise MapError("路段里程或耗时与结果不符")
    if ready:
        _check_asset(route, root, "road")
    elif "asset_ref" in route or "asset" in route:
        raise MapError("仅导航链接时请移除旧路线图")
    if route["signature"] != _signature(day):
        raise MapError("日程已调整，请更新当天路线图")


def validate_route_maps(packet, report, packet_root=None):
    """Check generated routes without contacting any external services."""
    for i, day in enumerate(packet.get("days") or []):
        if not isinstance(day,dict) or "route_map" not in day:
            continue
        location = f"days[{i}].route_map"
        try:
            _check_day(day, packet_root)
            if day["route_map"]["status"] == "links_only":
                report.warn(location, "该日保留逐段高德导航，未生成道路图")
        except MapError as exc:
            report.error(location, str(exc))
        except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError):
            report.error(location, "路线数据或本地图片不可用")
    trip = packet.get("trip")
    if isinstance(trip, dict) and "amap_map" in trip:
        try:
            personal = trip["amap_map"]
            if (not _valid_uri(personal["uri"])
                    or personal["signature"] != _personal_signature(packet, personal)):
                raise MapError("专属地图与当前行程不符")
            if "asset" in personal or "asset_ref" in personal:
                _check_asset(personal, packet_root, "qr")
        except (KeyError, TypeError, AttributeError, ValueError, OSError, OverflowError):
            report.error("trip.amap_map", "高德地图入口、二维码或停靠点已变化")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("build","request","attach"):
        sub = commands.add_parser(command)
        sub.add_argument("packet", type=Path)
        sub.add_argument("--output", type=Path, required=True)
        if command == "build":
            sub.add_argument("--online", action="store_true", help="向高德查询道路与静态图")
        if command == "attach":
            sub.add_argument("--request", type=Path, required=True)
            sub.add_argument("--response", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        packet = json.loads(args.packet.read_text(encoding="utf-8"))
        root = args.packet.resolve().parent
        if args.output.resolve().parent != root or args.output.exists():
            raise MapError("输出请选择工作包同目录的新文件")
        if args.command == "request":
            output = mcp_request(packet)
        else:
            if args.command == "build":
                if not any("route_map" in d for d in packet["days"]):
                    raise MapError("请先为需要地图的日期添加停靠点")
                build_maps(packet, root, online=args.online)
            else:
                attach_map(packet, root, json.loads(args.request.read_text(encoding="utf-8")),
                           json.loads(args.response.read_text(encoding="utf-8")))
                print("地图二维码已生成" if "asset" in packet["trip"]["amap_map"]
                      else "当前缺少 qrcode，已保留高德地图入口")
            for i, day in enumerate(packet["days"],1):
                if "route_map" in day:
                    _check_day(day, root)
                    print(f"第 {i} 天", day["route_map"]["status"])
            output = packet
        _write_json_atomic(args.output, output)
    except MapError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"生成失败，请检查行程文件和路线字段（{type(exc).__name__}）", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
