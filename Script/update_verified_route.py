import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path
import re


DEFAULT_CACHE = Path(__file__).resolve().parents[1] / "WorkSpace" / ".agent-cache" / "verified-routes.jsonl"
REQUIRED_FIELDS = [
    "id",
    "status",
    "title",
    "tags",
    "route_type",
    "project",
    "open",
    "check",
    "warn",
    "updated_at",
]
LIST_FIELDS = {"tags", "route_type", "project", "open", "check", "warn"}


def load_routes(cache_path):
    routes = []
    ids = set()

    if not cache_path.exists():
        return routes

    with cache_path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            text = line.strip()
            if not text:
                continue

            try:
                route = json.loads(text)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"Invalid JSON at line {line_no}: {exc}") from exc

            route_id = route.get("id")
            if not route_id:
                raise SystemExit(f"Missing id at line {line_no}")
            if route_id in ids:
                raise SystemExit(f"Duplicate id '{route_id}' at line {line_no}")

            ids.add(route_id)
            routes.append(route)

    return routes


def validate_required_fields(route):
    missing = [field for field in REQUIRED_FIELDS if field not in route]
    if missing:
        route_id = route.get("id", "<unknown>")
        raise SystemExit(f"Route {route_id} missing required field(s): {', '.join(missing)}")

    for field in LIST_FIELDS:
        if not isinstance(route[field], list):
            route_id = route.get("id", "<unknown>")
            raise SystemExit(f"Route {route_id} field '{field}' must be a list")

    title = route.get("title", "")
    if re.search(r"工单\s*#|R\d{6,}", title):
        route_id = route.get("id", "<unknown>")
        raise SystemExit(f"Route {route_id} title must be a short business title, not a ticket title: {title}")


def uniq(values):
    result = []
    for value in values or []:
        if value and value not in result:
            result.append(value)
    return result


def normalize_route(route):
    if all(field in route for field in ("project", "open", "check", "warn")):
        normalized = {
            "id": route.get("id"),
            "status": route.get("status", "active"),
            "title": shorten_title(route.get("title", "")),
            "tags": route.get("tags", []),
            "route_type": route.get("route_type", ["unknown"]),
            "project": route.get("project", []),
            "open": route.get("open", []),
            "check": route.get("check", []),
            "warn": route.get("warn", []),
            "updated_at": route.get("updated_at", datetime.now().strftime("%Y-%m-%d")),
        }
        validate_required_fields(normalized)
        return normalized

    open_values = route.get("quick_open") or route.get("verified_paths") or []
    check_values = route.get("anchors") or []
    warn_values = route.get("warn") or route.get("pitfalls") or []

    if any(is_project_level_path(path) for path in open_values):
        if "缓存粒度不足，命中后需要扩大源码搜索" not in warn_values:
            warn_values = list(warn_values) + ["缓存粒度不足，命中后需要扩大源码搜索"]

    normalized = {
        "id": route.get("id"),
        "status": route.get("status", "active"),
        "title": shorten_title(route.get("title", route.get("trigger", ""))),
        "tags": route.get("tags", []),
        "route_type": route.get("route_type", ["unknown"]),
        "project": route.get("project_candidates", []),
        "open": uniq(open_values)[:3],
        "check": uniq(check_values)[:8],
        "warn": uniq(warn_values)[:5],
        "updated_at": route.get("updated_at", datetime.now().strftime("%Y-%m-%d")),
    }
    validate_required_fields(normalized)
    return normalized


def shorten_title(title):
    text = str(title or "").strip()
    text = re.sub(r"^工单\s*#?[^-]+-\s*", "", text)
    text = re.sub(r"^工单\s*-\s*", "", text)
    text = re.sub(r"^BUG\s*-\s*", "BUG-", text)
    text = re.sub(r"（R\d+）", "", text)
    text = re.sub(r"\(R\d+\)", "", text)
    text = re.sub(r"^(?:自定义需求|本地正式工单)\s*-\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.strip(" 。.")
    return text


def is_project_level_path(path):
    text = str(path).replace("/", "\\")
    if not text.startswith("WorkSpace\\"):
        return False

    parts = [part for part in text.split("\\") if part]
    return len(parts) <= 2


def backup_cache(cache_path):
    if not cache_path.exists():
        return None

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    backup_path = cache_path.with_name(f"{cache_path.name}.bak.{stamp}")
    shutil.copy2(cache_path, backup_path)
    return backup_path


def write_routes(cache_path, routes):
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("w", encoding="utf-8", newline="\n") as f:
        for route in routes:
            f.write(json.dumps(route, ensure_ascii=False, separators=(",", ":")))
            f.write("\n")


def parse_json_arg(value, label):
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid {label}: {exc}") from exc


def load_route_payload(args):
    payloads = [bool(args.route_json), bool(args.route_file), bool(args.fields_json)]
    if sum(payloads) != 1:
        raise SystemExit("Provide exactly one of --route-json, --route-file, or --fields-json")

    if args.route_json:
        route = parse_json_arg(args.route_json, "--route-json")
        if not isinstance(route, dict):
            raise SystemExit("--route-json must be a JSON object")
        return route, False

    if args.route_file:
        route_path = Path(args.route_file)
        try:
            route = json.loads(route_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSON file {route_path}: {exc}") from exc
        if not isinstance(route, dict):
            raise SystemExit("--route-file must contain a JSON object")
        return route, False

    fields = parse_json_arg(args.fields_json, "--fields-json")
    if not isinstance(fields, dict):
        raise SystemExit("--fields-json must be a JSON object")
    if not args.id:
        raise SystemExit("--id is required with --fields-json")
    return fields, True


def cmd_validate(args):
    routes = load_routes(Path(args.cache))

    if args.strict:
        for route in routes:
            validate_required_fields(normalize_route(route) if args.compat else route)

    print(f"OK: {len(routes)} route(s) parsed from {args.cache}")


def cmd_upsert(args):
    cache_path = Path(args.cache)
    routes = load_routes(cache_path)
    payload, patch_existing = load_route_payload(args)

    target_id = args.id or payload.get("id")
    if not target_id:
        raise SystemExit("Route id is required")

    matched = False
    for index, route in enumerate(routes):
        if route.get("id") != target_id:
            continue

        matched = True
        if patch_existing:
            updated = dict(route)
            updated.update(payload)
            if args.touch:
                updated["updated_at"] = datetime.now().strftime("%Y-%m-%d")
        else:
            updated = payload

        updated = normalize_route(updated) if args.slim else updated
        validate_required_fields(updated)
        routes[index] = updated
        break

    if not matched:
        if patch_existing:
            raise SystemExit(f"Cannot patch missing route id: {target_id}")
        payload = normalize_route(payload) if args.slim else payload
        validate_required_fields(payload)
        routes.append(payload)

    backup_path = backup_cache(cache_path) if not args.no_backup else None
    write_routes(cache_path, routes)
    load_routes(cache_path)

    action = "updated" if matched else "appended"
    print(f"OK: route {target_id} {action}")
    if backup_path:
        print(f"Backup: {backup_path}")


def cmd_slim(args):
    cache_path = Path(args.cache)
    routes = load_routes(cache_path)
    slim_routes = [normalize_route(route) for route in routes]

    backup_path = backup_cache(cache_path) if not args.no_backup else None
    write_routes(cache_path, slim_routes)
    load_routes(cache_path)

    print(f"OK: slimmed {len(slim_routes)} route(s)")
    if backup_path:
        print(f"Backup: {backup_path}")


def cmd_shorten_title(args):
    cache_path = Path(args.cache)
    routes = load_routes(cache_path)
    changed = 0

    for route in routes:
        old_title = route.get("title", "")
        new_title = shorten_title(old_title)
        if new_title != old_title:
            route["title"] = new_title
            changed += 1

    backup_path = backup_cache(cache_path) if not args.no_backup else None
    write_routes(cache_path, routes)
    load_routes(cache_path)

    print(f"OK: shortened {changed} title(s)")
    if backup_path:
        print(f"Backup: {backup_path}")


def cmd_search(args):
    routes = load_routes(Path(args.cache))
    count = 0

    for line_no, route in enumerate(routes, 1):
        slim = normalize_route(route)
        text = json.dumps(slim, ensure_ascii=False)
        if args.query and not all(keyword in text for keyword in args.query):
            continue

        count += 1
        print(f"line: {line_no}")
        print(f"id: {slim['id']}")
        print(f"title: {slim['title']}")
        print(f"route_type: {slim['route_type']}")
        print(f"project: {slim['project']}")
        print(f"open: {slim['open']}")
        print(f"check: {slim['check']}")
        print(f"warn: {slim['warn']}")
        print()

        if args.limit and count >= args.limit:
            break

    print(f"OK: {count} route(s) matched")


def build_parser():
    parser = argparse.ArgumentParser(description="Validate, append, update, search, or slim verified route cache entries.")
    parser.add_argument("--cache", default=str(DEFAULT_CACHE), help="Path to verified-routes.jsonl")

    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="Validate JSONL parseability")
    validate.add_argument("--strict", action="store_true", help="Require the short AI route-table fields on every route")
    validate.add_argument("--compat", action="store_true", help="Accept legacy fields by normalizing routes before strict validation")
    validate.set_defaults(func=cmd_validate)

    upsert = subparsers.add_parser("upsert", help="Append a route or update an existing route by id")
    upsert.add_argument("--id", help="Route id to update; required with --fields-json")
    upsert.add_argument("--route-json", help="Complete route JSON object")
    upsert.add_argument("--route-file", help="Path to a complete route JSON object")
    upsert.add_argument("--fields-json", help="JSON object with fields to merge into an existing route")
    upsert.add_argument("--no-backup", action="store_true", help="Do not create a .bak timestamped backup")
    upsert.add_argument("--touch", action="store_true", help="Set updated_at to today's date when patching")
    upsert.add_argument("--slim", action="store_true", help="Normalize the route into the short AI route-table schema")
    upsert.set_defaults(func=cmd_upsert)

    slim = subparsers.add_parser("slim", help="Rewrite all routes into the short AI route-table schema")
    slim.add_argument("--no-backup", action="store_true", help="Do not create a .bak timestamped backup")
    slim.set_defaults(func=cmd_slim)

    shorten = subparsers.add_parser("shorten-title", help="Remove ticket numbers and R numbers from route titles")
    shorten.add_argument("--no-backup", action="store_true", help="Do not create a .bak timestamped backup")
    shorten.set_defaults(func=cmd_shorten_title)

    search = subparsers.add_parser("search", help="Search routes and print only short fields")
    search.add_argument("query", nargs="*", help="Keywords; all must match")
    search.add_argument("--limit", type=int, default=10, help="Maximum number of routes to print")
    search.set_defaults(func=cmd_search)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
