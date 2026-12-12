#!/usr/bin/env python3
"""创建无 TAPD 编号但按正式流程管理的本地工单。"""

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TICKETS_DIR = REPO_ROOT / "工单"
TEMPLATE_PATH = REPO_ROOT / "Templates" / "ticket_template.md"
LOCAL_TICKET_PATTERN = re.compile(r"^LOCAL-(\d{8})-(\d{3})_(.+)$")


def sanitize_filename(value: str, max_length: int = 50) -> str:
    """清理 Windows 文件名非法字符并限制长度。"""
    value = re.sub(r'[<>:"/\\|?*]', "_", value).strip(". ")
    value = re.sub(r"\s+", " ", value)
    return value[:max_length].rstrip(". ")


def normalize_requirement_id(value: str) -> str:
    """规范化可选的 R 需求编号。"""
    match = re.search(r"R\d+", value or "", re.IGNORECASE)
    return match.group(0).upper() if match else ""


def next_ticket_id(tickets_dir: Path, date_value: str) -> str:
    """在全部工单生命周期目录中计算当天的下一个 LOCAL 编号。"""
    date_token = date_value.replace("-", "")
    highest = 0
    if tickets_dir.exists():
        for child in tickets_dir.rglob(f"LOCAL-{date_token}-???_*"):
            if not child.is_dir():
                continue
            match = LOCAL_TICKET_PATTERN.match(child.name)
            if match and match.group(1) == date_token:
                highest = max(highest, int(match.group(2)))
    return f"LOCAL-{date_token}-{highest + 1:03d}"


def create_ticket(args: argparse.Namespace) -> Path:
    title = args.title.strip()
    clean_title = sanitize_filename(title)
    if not clean_title:
        raise ValueError("标题清理后为空，请使用有效标题")

    date_value = args.date or datetime.now().strftime("%Y-%m-%d")
    try:
        created_date = datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("日期格式必须为 YYYY-MM-DD") from exc

    created_time = created_date.strftime("%Y-%m-%d 00:00:00")
    if not args.date:
        created_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    ticket_id = next_ticket_id(args.tickets_dir, date_value)
    ticket_dir = args.tickets_dir / "待处理" / f"{ticket_id}_{clean_title}"
    if ticket_dir.exists():
        raise FileExistsError(f"本地正式工单目录已存在: {ticket_dir}")

    content = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "{TICKET_ID}": ticket_id,
        "{REQUIREMENT_ID}": normalize_requirement_id(args.requirement_id or title),
        "{TICKET_TITLE}": title,
        "{PRIORITY}": args.priority,
        "{STATUS}": "待处理",
        "{ASSIGNEE}": args.assignee or "未分配",
        "{CREATE_TIME}": created_time,
        "{DUE_TIME}": args.due or "无",
        "{DESCRIPTION}": args.description or "<!-- 填写需求背景、业务目标和范围。 -->",
        "{DATE}": date_value,
    }
    for placeholder, value in replacements.items():
        content = content.replace(placeholder, value)

    ticket_dir.mkdir(parents=True)
    (ticket_dir / "images").mkdir()
    (ticket_dir / "docs").mkdir()
    (ticket_dir / "README.md").write_text(content, encoding="utf-8")
    return ticket_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="创建 LOCAL 编号的本地正式工单")
    parser.add_argument("title", help="工单标题")
    parser.add_argument("--priority", default="无", help="优先级，默认无")
    parser.add_argument("--requirement-id", default="", help="关联需求编号，例如 R10004")
    parser.add_argument("--assignee", default="", help="负责人")
    parser.add_argument("--description", default="", help="工单描述")
    parser.add_argument("--date", help="创建日期，格式 YYYY-MM-DD，默认今天")
    parser.add_argument("--due", default="", help="预计完成时间")
    parser.add_argument("--tickets-dir", type=Path, default=DEFAULT_TICKETS_DIR, help=argparse.SUPPRESS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        path = create_ticket(args)
        print(f"本地正式工单已创建: {path}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
