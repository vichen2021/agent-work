#!/usr/bin/env python3
"""
工单总结生成脚本
根据工单完成情况生成总结文档
"""

import json
import re
from pathlib import Path
from datetime import datetime


def load_config():
    """加载配置文件"""
    config_path = Path(__file__).parent.parent / "Config" / "config.json"
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def find_ticket_readme(config, ticket_id):
    """兼容旧版单文件工单、当前目录式工单和已完成归档目录。"""
    path_keys = ('tickets_completed', 'tickets_active', 'tickets_pending')

    for path_key in path_keys:
        base_path = Path(config['paths'][path_key])
        legacy_path = base_path / f"{ticket_id}.md"
        if legacy_path.exists():
            return legacy_path

        for ticket_dir in sorted(base_path.rglob(f"{ticket_id}_*")):
            readme_path = ticket_dir / "README.md"
            if readme_path.exists():
                return readme_path

    return None


def extract_field(content, label, default=''):
    """提取单行字段，空字段返回默认值且不跨行吞掉下一节标题。"""
    pattern = rf"^- \*\*{re.escape(label)}\*\*[：:][ \t]*([^\r\n]*)$"
    match = re.search(pattern, content, re.MULTILINE)
    if not match:
        return default
    value = match.group(1).strip()
    return value or default


def extract_heading_section(content, heading, allowed_levels=(2,), default='无'):
    """按 Markdown 标题层级提取内容，遇到同级或更高层级标题时停止。"""
    lines = content.splitlines()
    start_index = None
    start_level = None
    for index, line in enumerate(lines):
        match = re.match(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", line)
        if match and len(match.group(1)) in allowed_levels and match.group(2) == heading:
            start_index = index + 1
            start_level = len(match.group(1))
            break
    if start_index is None or start_level is None:
        return default

    section_lines = []
    for line in lines[start_index:]:
        match = re.match(r"^(#{1,6})[ \t]+", line)
        if match and len(match.group(1)) <= start_level:
            break
        section_lines.append(line)
    section = "\n".join(section_lines).strip()
    return section or default


def extract_section(content, heading, default='无'):
    return extract_heading_section(content, heading, allowed_levels=(2,), default=default)


def extract_first_section(content, headings, default='无'):
    """按顺序兼容当前与历史 README 章节名。"""
    for heading in headings:
        section = extract_section(content, heading, default='')
        if section:
            return section
    return default


def extract_labeled_block(content, label, default='无'):
    """兼容工作日志中使用 **标签**: 表示的历史内容块。"""
    lines = content.splitlines()
    pattern = re.compile(rf"^\*\*{re.escape(label)}\*\*[：:][ \t]*(.*)$")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        block = [match.group(1)] if match.group(1).strip() else []
        for next_line in lines[index + 1:]:
            if re.match(r"^#{1,6}[ \t]+", next_line) or re.match(r"^\*\*.+?\*\*[：:]", next_line):
                break
            if next_line.strip() == "---":
                break
            block.append(next_line)
        value = "\n".join(block).strip()
        return value or default
    return default


def extract_section_or_label(content, headings, labels=(), default='无'):
    section = extract_first_section(content, headings, default='')
    if section:
        return section
    for label in labels:
        block = extract_labeled_block(content, label, default='')
        if block:
            return block
    return default


def extract_notes(content, default='无'):
    """优先提取明确的问题与解决方案，避免把备注内嵌的缓存章节重复写入。"""
    problem_section = extract_section(content, '问题与解决方案', default='')
    if problem_section:
        return problem_section
    labeled_parts = []
    for label in ('遇到的问题', '解决方案'):
        value = extract_labeled_block(content, label, default='')
        if value:
            labeled_parts.append(f"**{label}**: {value}")
    if labeled_parts:
        return "\n\n".join(labeled_parts)
    return extract_section(content, '备注', default=default)


def validate_summary(summary):
    """拒绝明显损坏或仍含模板占位符的总结。"""
    unresolved = re.findall(r"\{[A-Z][A-Z0-9_]*\}", summary)
    if unresolved:
        raise ValueError(f"总结仍包含模板占位符: {', '.join(sorted(set(unresolved)))}")
    if re.search(r"^- \*\*(?:开始时间|完成时间|耗时)\*\*:[ \t]*## ", summary, re.MULTILINE):
        raise ValueError("总结字段错误包含 Markdown 章节标题")


def generate_summary(ticket_id):
    """生成工单总结。"""
    config = load_config()

    ticket_path = find_ticket_readme(config, ticket_id)
    if ticket_path is None:
        print(f"工单不存在: {ticket_id}")
        return None

    with open(ticket_path, 'r', encoding='utf-8') as f:
        ticket_content = f.read()

    template_path = Path(__file__).parent.parent / "Templates" / "summary_template.md"
    with open(template_path, 'r', encoding='utf-8') as f:
        template = f.read()

    summary = template.replace('{TICKET_ID}', ticket_id)
    summary = summary.replace('{TICKET_TITLE}', extract_field(ticket_content, '标题'))
    summary = summary.replace('{START_TIME}', extract_field(ticket_content, '开始时间'))
    summary = summary.replace(
        '{COMPLETE_TIME}',
        extract_field(ticket_content, '实际完成', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    )
    summary = summary.replace('{DURATION}', extract_field(ticket_content, '总耗时', '未统计'))
    replacements = {
        '{DESCRIPTION}': extract_section(ticket_content, '工单描述'),
        '{IMPLEMENTATION}': extract_section(ticket_content, '实现方案'),
        '{CHANGE_LIST}': extract_first_section(ticket_content, ('修改清单', '代码修改详情')),
        '{CALL_FLOW}': extract_section(ticket_content, '接口调用流程'),
        '{VALIDATION}': extract_section_or_label(
            ticket_content, ('验证结果', '测试情况'), ('验证结果', '测试情况')
        ),
        '{WORK_LOG}': extract_section(ticket_content, '工作日志'),
        '{NOTES}': extract_notes(ticket_content),
        '{ROUTE_CACHE}': extract_heading_section(
            ticket_content, 'Verified Route Cache', allowed_levels=(2, 3)
        ),
    }
    for placeholder, value in replacements.items():
        summary = summary.replace(placeholder, value)

    validate_summary(summary)

    output_path = ticket_path.parent / f"{ticket_id}_summary.md"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(summary)

    print(f"总结已生成: {output_path}")
    return output_path


def main():
    import sys
    if len(sys.argv) < 2:
        print("用法: python generate_summary.py <ticket_id>")
        return

    ticket_id = sys.argv[1]

    generate_summary(ticket_id)


if __name__ == "__main__":
    main()
