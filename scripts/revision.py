"""Plan narrow updates against a fresh normalized snapshot, without writing it."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def steps_for_update(packet):
    control = packet["update_control"]
    allowed = set(control["allowed_sections"])
    steps = []
    for section in ("title", "days", "trip", "tips", "places_database", "checklist", "expenses_database"):
        if section not in allowed:
            continue
        if section == "trip":
            steps.append({"kind":"patch_extras", "section":"trip", "fields":["transport_options", "amap_map"]})
        elif section.endswith("_database"):
            steps.append({"kind":"patch_rows", "section":section, "database":section.split("_")[0],
                          "ids":control.get("record_ids", {}).get(section, [])})
        else:
            step = {"kind":"patch_blocks", "section":section}
            if section == "days":
                step["ids"] = control.get("day_ids", [])
            steps.append(step)
    return steps


def _index(rows):
    index = {x["id"]: x for x in rows}
    if len(index) != len(rows):
        raise ValueError("记录 ID 重复")
    return index


def plan_changes(baseline, current, proposed):
    """Return leaf-level differences only; deletions and divergent edits require review."""
    control = proposed["update_control"]
    if control["mode"] != "partial":
        raise ValueError("只比较局部修订")
    changes, conflicts = [], []
    for key in ("title", "days", "tips", "places_database", "checklist", "expenses_database"):
        if key not in control["allowed_sections"] and proposed.get(key) != current.get(key):
            if proposed.get(key) != baseline.get(key):
                conflicts.append([key])
    for field in ("transport_options", "amap_map"):
        if "trip" not in control["allowed_sections"]:
            before, live, new = (p.get("trip", {}).get(field) for p in (baseline, current, proposed))
            if new != live and new != before:
                conflicts.append(["trip", field])

    def walk(path, old, live, new):
        if old == new or live == new:
            return
        if all(isinstance(x, dict) for x in (old, live, new)):
            for key in sorted(set(old) | set(new)):
                if key not in new:
                    conflicts.append(path + [key])
                else:
                    walk(path + [key], old.get(key), live.get(key), new[key])
            return
        if all(isinstance(x, list) for x in (old, live, new)):
            if all(isinstance(row, dict) and row.get("id") for row in old + live + new):
                a, b, c = (_index(x) for x in (old, live, new))
                if list(a) != [k for k in c if k in a]:
                    conflicts.append(path)
                    return
                for key in c:
                    walk(path + [key], a.get(key), b.get(key), c[key])
                return
            if any(row not in new for row in old):
                conflicts.append(path)
                return
        if live != old or new in (None, "") or (path[-1] == "actual_amount" and old is not None):
            conflicts.append(path)
        else:
            changes.append({"path":path, "before":live, "after":new})

    for step in steps_for_update(proposed):
        key = step["section"]
        ids = step.get("ids", [])
        values = [snapshot.get(key) for snapshot in (baseline, current, proposed)]
        if (key == "days" and "day_ids" in control or key in control.get("record_ids", {})) and not ids:
            raise ValueError("已指定的日期或记录范围不能为空")
        if ids:
            rows = [_index(v["records"] if key.endswith("_database") else v) for v in values]
            if not set(ids) <= set(rows[2]):
                raise ValueError("目标日期或记录不存在")
            for other in sorted(set(rows[0]) | set(rows[1]) | set(rows[2])):
                if other not in ids and rows[2].get(other) not in (rows[0].get(other), rows[1].get(other)):
                    conflicts.append([key, other])
            for identity in ids:
                walk([key] + (["records"] if key.endswith("_database") else []) + [identity],
                     *(table.get(identity) for table in rows))
        elif step.get("fields"):
            for field in step["fields"]:
                walk([key, field], *(v.get(field) for v in values))
        else:
            walk([key], *values)
    return {"changes": changes if not conflicts else [], "conflicts": conflicts}


def main():
    parser = argparse.ArgumentParser(description="比较上次发布、最新回读和拟发布工作包")
    for name in ("baseline", "current", "proposed"):
        parser.add_argument(name, type=Path)
    paths = vars(parser.parse_args())
    result = plan_changes(*(json.loads(path.read_text(encoding="utf-8")) for path in paths.values()))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["conflicts"]))


if __name__ == "__main__":
    raise SystemExit(main())
