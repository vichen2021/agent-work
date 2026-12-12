#!/usr/bin/env python3
"""
周报生成脚本
从本地工单目录生成团队周报 Excel。
"""

import argparse
import json
import re
import shutil
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from openpyxl import load_workbook
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    print("错误: 未安装 openpyxl 库")
    print("请运行: pip install openpyxl")
    raise SystemExit(1)


ROOT = Path(__file__).resolve().parent.parent
WEEKLY_DATA_DIR = ROOT / "周报" / ".data"
DEFAULT_TEMPLATE = WEEKLY_DATA_DIR / "团队周报模板.xlsx"
DEFAULT_AI_FIELDS = WEEKLY_DATA_DIR / "weekly_report_ai_fields.json"
SOURCE_OPTIONS = ["平台", "合规", "财务", "坐席", "OA"]


@dataclass
class Ticket:
    path: Path
    bucket: str
    title: str
    readme: str


def load_config():
    config_path = ROOT / "Config" / "config.json"
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_args():
    parser = argparse.ArgumentParser(description="生成团队周报")
    parser.add_argument("--week-start", help="本周开始日期，格式 YYYY-MM-DD，默认取本周一")
    parser.add_argument("--week-end", help="本周结束日期，格式 YYYY-MM-DD，默认取本周六")
    parser.add_argument("--next-start", help="下周开始日期，格式 YYYY-MM-DD，默认为本周结束后第一个周一")
    parser.add_argument("--next-end", help="下周结束日期，格式 YYYY-MM-DD，默认为下周五")
    parser.add_argument("--template", default=str(DEFAULT_TEMPLATE), help="周报模板路径")
    parser.add_argument("--output", help="输出文件路径，默认输出到 周报 目录")
    parser.add_argument("--ai-fields", default=str(DEFAULT_AI_FIELDS), help="AI 生成的周报字段 JSON 路径")
    parser.add_argument("--strict-ai-fields", action="store_true", help="AI 字段 JSON 未覆盖本次周报全部工单时中止生成")
    return parser.parse_args()


def parse_date(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def default_dates(args):
    today = date.today()
    this_monday = today - timedelta(days=today.weekday())
    week_start = parse_date(args.week_start) if args.week_start else this_monday - timedelta(days=7)
    week_end = parse_date(args.week_end) if args.week_end else week_start + timedelta(days=4)
    next_start = parse_date(args.next_start) if args.next_start else week_start + timedelta(days=7)
    next_end = parse_date(args.next_end) if args.next_end else next_start + timedelta(days=4)
    return week_start, week_end, next_start, next_end


def clean_owner(owner):
    return re.sub(r"[;；,\s]+$", "", owner or "").strip()


def read_text(path):
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8-sig")


def field_value(text, label):
    pattern = rf"- \*\*{re.escape(label)}\*\*:\s*(.*)"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def title_from_readme(folder, readme):
    title = field_value(readme, "标题")
    if title:
        return title
    first = readme.splitlines()[0] if readme.splitlines() else ""
    match = re.search(r"# 工单 #\S+ - (.+)", first)
    if match:
        return match.group(1).strip()
    return re.sub(r"^\d+_", "", folder.name)


def ticket_no(title, folder_name, readme=""):
    requirement_id = field_value(readme, "需求编号")
    match = re.search(r"R\d+", requirement_id, re.IGNORECASE)
    if not match:
        match = re.search(r"R\d+", f"{title} {folder_name}", re.IGNORECASE)
    return match.group(0).upper() if match else ""


def strip_ticket_no(title):
    title = re.sub(r"^\s*[\[【]\s*R\d+\s*[\]】]\s*", "", title, flags=re.IGNORECASE)
    title = re.sub(r"[（(]\s*R\d+\s*[）)]", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s*R\d+\s*", "", title, flags=re.IGNORECASE)
    title = re.sub(r"^\s*[\[【]\s*[\]】]\s*", "", title)
    return re.sub(r"\s+", " ", title).strip(" -_，,。")


def collect_tickets(config):
    paths = config.get("paths", {})
    buckets = [
        ("pending", paths.get("tickets_pending", "工单/待处理")),
        ("active", paths.get("tickets_active", "工单/进行中")),
        ("completed", paths.get("tickets_completed", "工单/已完成")),
    ]
    tickets = []
    for bucket, folder in buckets:
        root = (ROOT / folder).resolve()
        if not root.exists():
            continue
        for item in sorted(root.iterdir(), key=lambda p: p.name):
            if not item.is_dir() or item.name in {"归档", "搁置"}:
                continue
            readme_path = item / "README.md"
            if not readme_path.exists():
                continue
            readme = read_text(readme_path)
            tickets.append(Ticket(item, bucket, title_from_readme(item, readme), readme))
    return tickets


def checked_ratio(text):
    items = re.findall(r"^\s*-\s+\[([ xX])\]", text, flags=re.MULTILINE)
    if not items:
        return None
    done = sum(1 for item in items if item.lower() == "x")
    return done / len(items)


def created_by(ticket, cutoff):
    """历史周报不能纳入截止日之后才创建的工单。"""
    for label in ("创建时间", "创建日期"):
        value = field_value(ticket.readme, label)
        match = re.match(r"(\d{4}-\d{2}-\d{2})", value)
        if match:
            return parse_date(match.group(1)) <= cutoff
    match = re.match(r"LOCAL-(\d{8})-", ticket.path.name)
    if match:
        return datetime.strptime(match.group(1), "%Y%m%d").date() <= cutoff
    return True


def active_progress(ticket):
    status = field_value(ticket.readme, "状态").lower()
    if any(word in status for word in ["testing", "test", "待测试"]):
        return "90%"
    ratio = checked_ratio(ticket.readme)
    if ratio is None:
        return "30%"
    percent = max(10, min(90, round(ratio * 100 / 5) * 5))
    return f"{percent}%"


def summarize_goal(title, readme):
    base = strip_ticket_no(title)
    if len(base) <= 32:
        return base
    desc = extract_section(readme, "需求概述") or extract_section(readme, "业务目标") or extract_section(readme, "需求说明")
    if desc:
        sentence = re.split(r"[。；;\n]", desc.strip())[0]
        sentence = re.sub(r"\s+", "", sentence)
        if 8 <= len(sentence) <= 42:
            return sentence
    return base[:40].rstrip("，,；;。")


def extract_section(text, heading):
    pattern = rf"#+\s*{re.escape(heading)}\s*\n(.+?)(?=\n#+\s|\Z)"
    match = re.search(pattern, text, flags=re.S)
    return match.group(1).strip() if match else ""


def load_ai_fields(path):
    fields_path = Path(path)
    if not fields_path.exists():
        return {}
    with open(fields_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise SystemExit(f"AI 字段文件必须是 JSON 对象: {fields_path}")

    result = {}
    required_fields = {"source", "remark"}
    for raw_key, raw_value in data.items():
        key = str(raw_key).upper()
        if not isinstance(raw_value, dict):
            raise SystemExit(f"AI 字段条目必须是 JSON 对象: {key}")
        actual_fields = set(raw_value)
        if actual_fields != required_fields:
            missing = sorted(required_fields - actual_fields)
            extra = sorted(actual_fields - required_fields)
            details = []
            if missing:
                details.append("缺少 " + ", ".join(missing))
            if extra:
                details.append("多余 " + ", ".join(extra))
            raise SystemExit(f"AI 字段条目结构无效: {key} ({'; '.join(details)})")

        source = raw_value["source"]
        remark = raw_value["remark"]
        if source not in SOURCE_OPTIONS:
            raise SystemExit(
                f"AI 需求来源存在无效值: {key}={source or '<空>'}; "
                f"允许值: {', '.join(SOURCE_OPTIONS)}"
            )
        if not isinstance(remark, str):
            raise SystemExit(f"AI 备注必须是字符串: {key}")
        result[key] = {"source": source, "remark": remark.strip()}
    return result


def ticket_key(ticket):
    no = ticket_no(ticket.title, ticket.path.name, ticket.readme)
    if no:
        return no
    return ticket.path.name.split("_", 1)[0].upper()


def report_ticket_keys(tickets):
    keys = []
    for ticket in tickets:
        if ticket.bucket not in {"active", "pending", "completed"}:
            continue
        key = ticket_key(ticket)
        if key and key not in keys:
            keys.append(key)
    return keys


def ticket_row(ticket, completed=False, ai_fields=None):
    no = ticket_no(ticket.title, ticket.path.name, ticket.readme)
    fields = (ai_fields or {}).get(ticket_key(ticket), {})
    return [
        no,
        summarize_goal(ticket.title, ticket.readme),
        fields.get("source", ""),
        "100%" if completed else active_progress(ticket),
        "",
        "",
        fields.get("remark", ""),
    ]


def plan_row(ticket, ai_fields=None):
    row = ticket_row(ticket, ai_fields=ai_fields)
    row[3] = "100%"
    return row


def dedupe_by_request(rows):
    seen = set()
    result = []
    for row in rows:
        key = row[0] or row[1]
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def copy_row_style(ws, src_row, dst_row):
    for col in range(1, 9):
        src = ws.cell(src_row, col)
        dst = ws.cell(dst_row, col)
        dst._style = copy(src._style)
        dst.font = copy(src.font)
        dst.fill = copy(src.fill)
        dst.border = copy(src.border)
        dst.alignment = copy(src.alignment)
        dst.number_format = src.number_format
        dst.protection = copy(src.protection)
    ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height


def ensure_rows(ws, start_row, current_count, needed_count):
    if needed_count <= current_count:
        return current_count
    insert_at = start_row + current_count
    for _ in range(needed_count - current_count):
        # openpyxl 插行不会移动合并区域，须同步下移后续模板标题，避免遮盖数据。
        merged_ranges = [
            str(area) for area in ws.merged_cells.ranges
            if area.min_row >= insert_at
        ]
        for area in merged_ranges:
            ws.unmerge_cells(area)
        # openpyxl 同样不会移动行尺寸；同步下移，保留下周计划的模板行高。
        for row_index in sorted(ws.row_dimensions, reverse=True):
            if row_index >= insert_at:
                dimension = copy(ws.row_dimensions[row_index])
                dimension.index = row_index + 1
                ws.row_dimensions[row_index + 1] = dimension
                del ws.row_dimensions[row_index]
        ws.insert_rows(insert_at)
        from openpyxl.worksheet.cell_range import CellRange
        for area in merged_ranges:
            shifted = CellRange(area)
            shifted.shift(row_shift=1)
            ws.merge_cells(str(shifted))
        copy_row_style(ws, insert_at - 1, insert_at)
        insert_at += 1
    return needed_count


def clear_validations(ws):
    for dv in list(ws.data_validations.dataValidation):
        ws.data_validations.dataValidation.remove(dv)


def add_source_validation(ws, ranges):
    dv = DataValidation(
        type="list",
        formula1=f'"{",".join(SOURCE_OPTIONS)}"',
        allow_blank=True,
        showDropDown=False,
        showErrorMessage=True,
        errorTitle="需求来源无效",
        error="请选择：平台、合规、财务、坐席、OA",
    )
    ws.add_data_validation(dv)
    for target in ranges:
        dv.add(target)


def write_table(ws, start_row, rows, owner):
    for index, data in enumerate(rows, 1):
        row = start_row + index - 1
        ws.cell(row, 1).value = index
        ws.cell(row, 2).value = data[0]
        ws.cell(row, 3).value = data[1]
        ws.cell(row, 4).value = data[2]
        ws.cell(row, 5).value = data[3]
        ws.cell(row, 6).value = owner
        ws.cell(row, 7).value = data[5]
        ws.cell(row, 8).value = data[6]
    return start_row + len(rows) - 1


def build_report(
    config,
    template,
    output,
    dates,
    ai_fields_path=None,
    strict_ai_fields=False,
):
    week_start, week_end, next_start, next_end = dates
    tickets = collect_tickets(config)
    ai_fields = load_ai_fields(ai_fields_path) if ai_fields_path else {}
    missing_fields = [key for key in report_ticket_keys(tickets) if key not in ai_fields]
    if missing_fields:
        message = "AI 字段文件未覆盖这些工单: " + ", ".join(missing_fields)
        if strict_ai_fields:
            raise SystemExit(message)
        print("警告: " + message)
    current = [t for t in tickets if t.bucket in {"active", "completed"} and created_by(t, week_end)]
    upcoming = [t for t in tickets if t.bucket in {"active", "pending"} and created_by(t, next_end)]

    def is_local(ticket):
        return ticket.path.name.startswith(("LOCAL-", "CUSTOM-", "自定义需求_"))

    current.sort(key=lambda t: (is_local(t), t.bucket != "active"))
    upcoming.sort(key=is_local)
    current_rows = dedupe_by_request([
        ticket_row(t, completed=t.bucket == "completed", ai_fields=ai_fields) for t in current
    ])
    next_rows = dedupe_by_request([plan_row(t, ai_fields=ai_fields) for t in upcoming])

    try:
        shutil.copyfile(template, output)
    except PermissionError:
        raise SystemExit(f"无法写入输出文件，请先关闭已打开的 Excel 文件: {output}")
    wb = load_workbook(output)
    ws = wb["周报"]

    current_count = ensure_rows(ws, 5, 10, max(1, len(current_rows)))
    next_header = 5 + current_count + 3
    next_start_row = next_header + 1
    next_count = ensure_rows(ws, next_start_row, 8, max(1, len(next_rows)))

    ws["A1"] = "部门："
    ws["C1"] = "团队"
    ws["A2"] = "团队周报"
    ws["A3"] = f"本周工作情况({week_start:%Y-%m-%d}至{week_end:%Y-%m-%d})"
    ws.cell(next_header - 1, 1).value = f"下周工作计划({next_start:%Y-%m-%d}至{next_end:%Y-%m-%d})"

    owner = clean_owner(config.get("filters", {}).get("owner", ""))

    for row in range(5, 5 + current_count):
        for col in range(1, 9):
            ws.cell(row, col).value = None
        ws.cell(row, 1).value = row - 4
    for row in range(next_start_row, next_start_row + next_count):
        for col in range(1, 9):
            ws.cell(row, col).value = None
        ws.cell(row, 1).value = row - next_start_row + 1

    write_table(ws, 5, current_rows, owner)
    write_table(ws, next_start_row, next_rows, owner)

    clear_validations(ws)
    add_source_validation(ws, [f"D5:D{4 + current_count}", f"D{next_start_row}:D{next_start_row + next_count - 1}"])

    ws.print_area = f"A1:H{next_start_row + next_count + 1}"
    wb.save(output)
    return output, len(current_rows), len(next_rows)


def main():
    args = parse_args()
    config = load_config()
    dates = default_dates(args)
    template = Path(args.template)
    if not template.exists():
        print(f"模板不存在: {template}")
        return
    week_start, week_end, _, _ = dates
    output = Path(args.output) if args.output else ROOT / "周报" / f"团队周报({week_start:%Y-%m-%d}至{week_end:%Y-%m-%d})_{clean_owner(config.get('filters', {}).get('owner', ''))}.xlsx"
    output.parent.mkdir(parents=True, exist_ok=True)
    output, current_count, next_count = build_report(
        config,
        template,
        output,
        dates,
        args.ai_fields,
        args.strict_ai_fields,
    )
    print(f"周报已生成: {output}")
    print(f"本周工作: {current_count} 条")
    print(f"下周计划: {next_count} 条")


if __name__ == "__main__":
    main()
