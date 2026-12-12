#!/usr/bin/env python3
"""创建按日期归档的临时工单，并维护当天索引。"""

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "工单" / "临时工单"
TEMPLATE_DIR = REPO_ROOT / "Templates"
TICKET_PATTERN = re.compile(r"^(L\d{8}-\d{3})_(.+)$")


def sanitize_filename(value: str, max_length: int = 50) -> str:
    """清理 Windows 文件名非法字符。"""
    value = re.sub(r'[<>:"/\\|?*]', "_", value).strip(". ")
    value = re.sub(r"\s+", " ", value)
    return value[:max_length].rstrip(". ")


def load_template(name: str) -> str:
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def extract_field(content: str, label: str, default: str = "") -> str:
    pattern = rf"^- \*\*{re.escape(label)}\*\*[：:]\s*(.*)$"
    match = re.search(pattern, content, re.MULTILINE)
    return match.group(1).strip() if match else default


def extract_title(content: str, default: str) -> str:
    match = re.search(r"^# 临时工单 \S+ - (.+)$", content, re.MULTILINE)
    return match.group(1).strip() if match else default


def escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def refresh_daily_index(day_dir: Path) -> Path:
    """根据当天任务 README 重建日期索引。"""
    rows = []
    if day_dir.exists():
        for task_dir in sorted(day_dir.iterdir()):
            match = TICKET_PATTERN.match(task_dir.name)
            readme_path = task_dir / "README.md"
            if not match or not task_dir.is_dir() or not readme_path.exists():
                continue

            content = readme_path.read_text(encoding="utf-8")
            ticket_id, folder_title = match.groups()
            values = (
                ticket_id,
                extract_field(content, "类型", "其他"),
                extract_title(content, folder_title),
                extract_field(content, "涉及项目", "未填写"),
                extract_field(content, "状态", "进行中"),
            )
            rows.append("| " + " | ".join(escape_table_cell(item) for item in values) + " |")

    day_dir.mkdir(parents=True, exist_ok=True)
    template = load_template("temporary_ticket_daily_template.md")
    content = template.replace("{DATE}", day_dir.name)
    content = content.replace("{TICKET_ROWS}", "\n".join(rows) if rows else "| - | - | 暂无临时工单 | - | - |")
    index_path = day_dir / "README.md"
    index_path.write_text(content, encoding="utf-8")
    return index_path


def next_ticket_id(day_dir: Path, date_value: str) -> str:
    highest = 0
    prefix = f"L{date_value.replace('-', '')}-"
    if day_dir.exists():
        for child in day_dir.iterdir():
            match = TICKET_PATTERN.match(child.name)
            if match and match.group(1).startswith(prefix):
                highest = max(highest, int(match.group(1).rsplit("-", 1)[1]))
    return f"{prefix}{highest + 1:03d}"


def create_ticket(args: argparse.Namespace, output_dir: Path) -> Path:
    title = args.title.strip()
    clean_title = sanitize_filename(title)
    if not clean_title:
        raise ValueError("标题清理后为空，请使用有效标题")

    date_value = args.date or datetime.now().strftime("%Y-%m-%d")
    try:
        created_date = datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("日期格式必须为 YYYY-MM-DD") from exc

    day_dir = output_dir / date_value
    ticket_id = next_ticket_id(day_dir, date_value)
    ticket_dir = day_dir / f"{ticket_id}_{clean_title}"
    if ticket_dir.exists():
        raise FileExistsError(f"临时工单目录已存在: {ticket_dir}")

    created_time = args.time or created_date.strftime("%Y-%m-%d 00:00")
    if not args.date and not args.time:
        created_time = datetime.now().strftime("%Y-%m-%d %H:%M")

    content = load_template("temporary_ticket_template.md")
    replacements = {
        "{TICKET_ID}": ticket_id,
        "{TICKET_TITLE}": title,
        "{TICKET_TYPE}": args.type,
        "{REQUESTER}": args.requester or "未填写",
        "{CREATE_TIME}": created_time,
        "{PROJECT}": args.project or "未填写",
        "{DESCRIPTION}": args.description or "<!-- 填写任务背景、处理范围和预期结果。 -->",
    }
    for placeholder, value in replacements.items():
        content = content.replace(placeholder, value)

    ticket_dir.mkdir(parents=True)
    (ticket_dir / "docs").mkdir()
    (ticket_dir / "README.md").write_text(content, encoding="utf-8")
    refresh_daily_index(day_dir)
    return ticket_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="创建并维护按日期归档的临时工单")
    parser.add_argument("title", nargs="?", help="临时任务标题")
    parser.add_argument("--type", default="其他", help="任务类型，例如 SQL查询、Bug修复")
    parser.add_argument("--requester", default="", help="提出人")
    parser.add_argument("--project", default="", help="涉及项目")
    parser.add_argument("--description", default="", help="任务说明")
    parser.add_argument("--date", help="创建日期，格式 YYYY-MM-DD，默认今天")
    parser.add_argument("--time", help="完整创建时间，默认当前时间")
    parser.add_argument("--refresh", action="store_true", help="重建指定日期的 README 索引")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not args.refresh and not args.title:
        parser.error("创建临时工单时必须提供标题")
    return args


def main() -> int:
    args = parse_args()
    try:
        if args.refresh:
            date_value = args.date or datetime.now().strftime("%Y-%m-%d")
            datetime.strptime(date_value, "%Y-%m-%d")
            path = refresh_daily_index(args.output_dir / date_value)
            print(f"日期索引已更新: {path}")
        else:
            path = create_ticket(args, args.output_dir)
            print(f"临时工单已创建: {path}")
            print(f"日期索引已更新: {path.parent / 'README.md'}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
