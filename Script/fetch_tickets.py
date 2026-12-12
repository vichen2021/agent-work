#!/usr/bin/env python3
"""
工单抓取脚本
从 TAPD 工单系统抓取分配给当前用户的工单
"""

import json
import os
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlsplit
import re

try:
    import requests
except ImportError:
    print("错误: 未安装 requests 库")
    print("请运行: pip install requests")
    exit(1)

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("错误: 未安装 beautifulsoup4 库")
    print("请运行: pip install beautifulsoup4")
    exit(1)


def load_config():
    """加载配置文件"""
    config_path = Path(__file__).parent.parent / "Config" / "config.json"
    if not config_path.exists():
        print("错误: 配置文件不存在，请复制 config.example.json 并重命名为 config.json")
        return None

    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def get_ticket_payload(ticket):
    """兼容 TAPD Story/Bug 两种返回结构"""
    return ticket.get('Story') or ticket.get('Bug') or {}


def get_ticket_type(ticket):
    """获取工单类型"""
    if 'Bug' in ticket:
        return 'bug'
    return 'story'


def request_tapd_items(api_url, auth, headers, params, statuses, item_label):
    """按状态从 TAPD 接口抓取条目"""
    all_items = []

    if statuses:
        print(f"正在查询{item_label}状态: {', '.join(statuses)}")

        for status in statuses:
            print(f"  查询{item_label}状态 '{status}'...")
            status_params = params.copy()
            status_params['status'] = status

            try:
                response = requests.get(api_url, auth=auth, headers=headers, params=status_params)

                if response.status_code != 200:
                    print(f"    HTTP 状态码: {response.status_code}")
                    print(f"    响应内容: {response.text}")
                    continue

                data = response.json()

                if data.get('status') == 1:
                    items = data.get('data', [])
                    print(f"    获取到 {len(items)} 个{item_label}")
                    all_items.extend(items)
                else:
                    print(f"    API 返回错误: {data.get('info', '未知错误')}")

            except requests.exceptions.RequestException as e:
                print(f"    请求失败: {e}")
    else:
        try:
            response = requests.get(api_url, auth=auth, headers=headers, params=params)

            if response.status_code != 200:
                print(f"HTTP 状态码: {response.status_code}")
                print(f"响应内容: {response.text}")
                response.raise_for_status()

            data = response.json()

            if data.get('status') == 1:
                all_items = data.get('data', [])
        except requests.exceptions.RequestException as e:
            print(f"请求失败: {e}")

    return all_items


def fetch_from_tapd(config):
    """从 TAPD 抓取需求和 Bug 工单"""
    ticket_system = config['ticket_system']
    base_url = ticket_system['base_url']
    workspace_id = ticket_system['workspace_id']

    # 支持两种认证方式
    headers = {}
    auth = None

    if 'access_token' in ticket_system and ticket_system['access_token']:
        # 使用个人访问令牌
        headers['Authorization'] = f"Bearer {ticket_system['access_token']}"
        print("使用个人访问令牌认证")
    else:
        # 使用 Basic Auth
        auth = (ticket_system['api_user'], ticket_system['api_password'])
        print("使用 Basic Auth 认证")

    # 构建查询参数
    story_params = {
        'workspace_id': workspace_id,
        'fields': 'id,name,description,status,priority,owner,creator,created,modified,begin,due'
    }
    bug_params = {
        'workspace_id': workspace_id,
        'fields': 'id,title,description,status,priority,current_owner,reporter,created,modified,due'
    }

    # 添加过滤条件
    filters = config.get('filters', {})
    if filters.get('owner'):
        story_params['owner'] = filters['owner']
        bug_params['current_owner'] = filters['owner']

    story_statuses = filters.get('status')
    bug_statuses = filters.get('bug_status', ['new'])

    stories = request_tapd_items(
        f"{base_url}/stories", auth, headers, story_params, story_statuses, "需求"
    )
    bugs = request_tapd_items(
        f"{base_url}/bugs", auth, headers, bug_params, bug_statuses, "Bug"
    )

    all_tickets = stories + bugs
    print(f"总共获取到 {len(all_tickets)} 个工单（需求 {len(stories)} 个，Bug {len(bugs)} 个）")
    return all_tickets


def sort_tickets(tickets):
    """
    排序工单：优先级降序 + 工单ID升序
    优先级映射：1=最高, 2=高, 3=中, 4=低, 空=最低
    """
    def get_sort_key(ticket):
        payload = get_ticket_payload(ticket)
        priority = payload.get('priority', '')
        ticket_id = payload.get('id', '0')

        # 优先级映射（数字越小优先级越高）
        priority_map = {
            '1': 1,
            '2': 2,
            '3': 3,
            '4': 4,
            'urgent': 1,
            'high': 2,
            'medium': 3,
            'low': 4,
            '': 5  # 空优先级最低
        }

        priority_value = priority_map.get(priority, 5)

        # 返回排序键：(优先级值, 工单ID)
        # 优先级值升序（数字小的优先），工单ID升序
        return (priority_value, int(ticket_id))

    sorted_tickets = sorted(tickets, key=get_sort_key)

    print("\n工单处理顺序（优先级 + ID升序）：")
    for i, ticket in enumerate(sorted_tickets, 1):
        payload = get_ticket_payload(ticket)
        priority = payload.get('priority', '无')
        ticket_id = payload.get('id', '')
        name = payload.get('name') or payload.get('title', '')
        ticket_type = get_ticket_type(ticket)
        print(f"{i}. [{ticket_type} 优先级:{priority}] {ticket_id} - {name}")

    return sorted_tickets


def get_existing_ticket_ids(output_dir):
    """获取已存在的工单ID集合"""
    existing_ids = set()
    output_path = Path(output_dir)

    if not output_path.exists():
        return existing_ids

    for folder in output_path.iterdir():
        if folder.is_dir():
            folder_name = folder.name
            # 文件夹格式: 工单ID_标题
            if '_' in folder_name:
                ticket_id = folder_name.split('_')[0]
                existing_ids.add(ticket_id)

    return existing_ids


def filter_duplicate_tickets(tickets, existing_ids):
    """过滤掉已存在的工单"""
    filtered = []
    duplicate_count = 0

    for ticket in tickets:
        payload = get_ticket_payload(ticket)
        ticket_id = payload.get('id', '')

        if ticket_id in existing_ids:
            duplicate_count += 1
            print(f"  [跳过] 工单 {ticket_id} 已存在")
        else:
            filtered.append(ticket)

    if duplicate_count > 0:
        print(f"\n过滤掉 {duplicate_count} 个已存在的工单")

    return filtered


def filter_old_tickets(tickets, days=30):
    """过滤掉创建日期超过指定天数的工单"""
    from datetime import timedelta

    filtered = []
    old_count = 0
    cutoff_date = datetime.now() - timedelta(days=days)

    for ticket in tickets:
        payload = get_ticket_payload(ticket)
        created_date = payload.get('created', '')
        ticket_id = payload.get('id', '')

        if not created_date:
            filtered.append(ticket)
            continue

        try:
            # 尝试解析日期格式 "2026-01-01 00:00:00" 或 "2026-01-01"
            created_dt = datetime.strptime(created_date[:10], '%Y-%m-%d')
            if created_dt < cutoff_date:
                old_count += 1
                print(f"  [跳过] 工单 {ticket_id} 创建于 {created_date}，超过 {days} 天")
            else:
                filtered.append(ticket)
        except ValueError:
            # 日期解析失败，保留该工单
            filtered.append(ticket)

    if old_count > 0:
        print(f"\n过滤掉 {old_count} 个创建超过 {days} 天的工单")

    return filtered


def load_template(template_name):
    """加载模板"""
    template_path = Path(__file__).parent.parent / "Templates" / template_name
    with open(template_path, 'r', encoding='utf-8') as f:
        return f.read()


def sanitize_filename(name):
    """清理文件名，移除不合法字符"""
    # 移除或替换不合法的文件名字符
    name = re.sub(r'[<>:"/\\|?*]', '', name)
    # 限制长度
    if len(name) > 50:
        name = name[:50]
    return name.strip()


def extract_requirement_id(title):
    """从标题开头的 [Rxxxx] 提取需求编号。"""
    match = re.match(r'^\s*\[\s*(R\d+)\s*\]', title or '', re.IGNORECASE)
    return match.group(1).upper() if match else ''


def download_image(url, save_path, auth=None, headers=None):
    """下载图片到本地"""
    try:
        response = requests.get(url, auth=auth, headers=headers, timeout=10)
        if response.status_code == 200:
            with open(save_path, 'wb') as f:
                f.write(response.content)
            return True
        else:
            print(f"下载图片失败: {url}, 状态码: {response.status_code}")
            return False
    except Exception as e:
        print(f"下载图片出错: {url}, 错误: {e}")
        return False


def download_image_with_cookie(url, save_path, cookie_str):
    """使用 Cookie 下载图片"""
    try:
        headers = {
            'Cookie': cookie_str,
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.tapd.cn/'
        }
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 200:
            with open(save_path, 'wb') as f:
                f.write(response.content)
            return True
        else:
            print(f"下载图片失败: {url}, 状态码: {response.status_code}")
            return False
    except Exception as e:
        print(f"下载图片出错: {url}, 错误: {e}")
        return False


def download_attachment(url, save_path):
    """通过 TAPD 返回的临时下载链接保存附件。"""
    try:
        response = requests.get(url, timeout=60)
        if response.status_code != 200:
            print(f"  [SKIP] 附件下载失败，状态码: {response.status_code}")
            return False

        content_type = response.headers.get('Content-Type', '').lower()
        if 'text/html' in content_type:
            print("  [SKIP] 附件下载返回 HTML，可能需要重新认证")
            return False

        with open(save_path, 'wb') as f:
            f.write(response.content)
        return True
    except requests.exceptions.RequestException as e:
        print(f"  [SKIP] 附件下载出错: {e}")
        return False


def fetch_ticket_attachments(ticket_id, ticket_type, ticket_folder, workspace_id,
                             api_base_url, auth=None, headers=None):
    """查询并下载指定工单的 TAPD 附件。"""
    params = {
        'workspace_id': workspace_id,
        'entry_id': ticket_id,
        'entry_type': ticket_type,
    }

    try:
        response = requests.get(
            f"{api_base_url}/attachments",
            auth=auth,
            headers=headers,
            params=params,
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.exceptions.RequestException, ValueError) as e:
        print(f"  [SKIP] 查询附件失败: {e}")
        return 0

    if data.get('status') != 1:
        print(f"  [SKIP] 查询附件失败: {data.get('info', '未知错误')}")
        return 0

    attachments = [item.get('Attachment', {}) for item in data.get('data', [])]
    attachments = [item for item in attachments if item.get('entry_id') == str(ticket_id)]
    if not attachments:
        print("  未检测到附件")
        return 0

    docs_dir = ticket_folder / "docs"
    docs_dir.mkdir(exist_ok=True)
    downloaded = 0

    print(f"  检测到 {len(attachments)} 个附件")
    for attachment in attachments:
        attachment_id = attachment.get('id')
        filename = sanitize_filename(attachment.get('filename') or f"attachment_{attachment_id}")
        if not attachment_id or not filename:
            continue

        try:
            link_response = requests.get(
                f"{api_base_url}/attachments/down",
                auth=auth,
                headers=headers,
                params={'workspace_id': workspace_id, 'id': attachment_id},
                timeout=20,
            )
            link_response.raise_for_status()
            link_data = link_response.json()
            download_url = (link_data.get('data', {}).get('Attachment', {})
                            .get('download_url'))
        except (requests.exceptions.RequestException, ValueError) as e:
            print(f"  [SKIP] 获取附件下载链接失败: {filename}, {e}")
            continue

        if link_data.get('status') != 1 or not download_url:
            print(f"  [SKIP] 获取附件下载链接失败: {filename}")
            continue

        save_path = docs_dir / filename
        if download_attachment(download_url, save_path):
            downloaded += 1
            print(f"  [OK] 附件已保存: {filename}")

    return downloaded


def process_description_with_images(description, ticket_folder, ticket_id, auth=None, headers=None, base_url='https://www.tapd.cn', cookie=None):
    """处理描述中的图片，下载并转换为本地引用"""
    if not description:
        return ''

    # 使用 BeautifulSoup 解析 HTML
    soup = BeautifulSoup(description, 'html.parser')

    # 查找所有图片标签
    images = soup.find_all('img')
    image_count = 0

    for img in images:
        img_url = img.get('src')
        if img_url:
            image_count += 1

            # 只向配置的站点发送认证信息，外站图片保留原链接。
            full_url = urljoin(base_url, img_url)
            if urlsplit(full_url)[:2] != urlsplit(base_url)[:2]:
                continue

            # 生成本地文件名
            img_ext = full_url.split('.')[-1].split('?')[0] or 'png'
            img_filename = f"image_{image_count}.{img_ext}"
            img_path = ticket_folder / "images" / img_filename

            # 尝试下载图片
            print(f"  下载图片 {image_count}")
            download_success = False

            # 优先使用 Cookie 下载
            if cookie:
                download_success = download_image_with_cookie(full_url, img_path, cookie)

            # Cookie 下载失败或没有 Cookie，尝试 auth/headers
            if not download_success:
                download_success = download_image(full_url, img_path, auth, headers)

            if download_success:
                # 下载成功，使用本地相对路径
                img['src'] = f"./images/{img_filename}"
                print(f"  [OK] 下载成功，保存为: {img_filename}")
            else:
                # 下载失败（403 权限问题），保留 TAPD URL
                img['src'] = full_url
                print(f"  [SKIP] 下载失败，保留 TAPD URL（需要登录 TAPD 查看）")

    # 转换为 Markdown 格式
    # 简单处理：提取文本和图片
    result = []
    for element in soup.descendants:
        if element.name == 'img':
            src = element.get('src', '')
            alt = element.get('alt', '图片')
            result.append(f"\n![{alt}]({src})\n")
        elif isinstance(element, str) and element.strip():
            result.append(element.strip())

    return '\n'.join(result)


def save_ticket(ticket_data, output_dir, ticket_template, auth=None, headers=None,
                base_url='https://www.tapd.cn', api_base_url='https://api.tapd.cn',
                workspace_id=None, cookie=None):
    """保存工单到本地（每个工单一个文件夹）"""
    # TAPD 工单数据结构，兼容 Story/Bug
    ticket = get_ticket_payload(ticket_data)
    ticket_type = get_ticket_type(ticket_data)

    ticket_id = ticket.get('id', 'unknown')
    ticket_name = ticket.get('name') or ticket.get('title', 'untitled')
    created_date = ticket.get('created', '')
    priority = ticket.get('priority', '无')
    due_date = ticket.get('due', '') or '无'

    # 清理标题
    clean_title = sanitize_filename(ticket_name)

    # 创建工单文件夹：工单ID_标题
    folder_name = f"{ticket_id}_{clean_title}"
    ticket_folder = Path(output_dir) / folder_name
    ticket_folder.mkdir(parents=True, exist_ok=True)

    # 创建子文件夹
    (ticket_folder / "images").mkdir(exist_ok=True)
    (ticket_folder / "docs").mkdir(exist_ok=True)

    # 保存工单文档 README.md
    readme_path = ticket_folder / "README.md"
    readme_content = ticket_template
    readme_content = readme_content.replace('{TICKET_ID}', str(ticket_id))
    readme_content = readme_content.replace('{REQUIREMENT_ID}', extract_requirement_id(ticket_name))
    readme_content = readme_content.replace('{TICKET_TITLE}', ticket_name or '')
    readme_content = readme_content.replace('{PRIORITY}', priority or '')
    readme_content = readme_content.replace('{STATUS}', ticket.get('status') or '')
    readme_content = readme_content.replace('{CREATE_TIME}', created_date or '')
    readme_content = readme_content.replace('{DUE_TIME}', due_date or '')
    assignee = ticket.get('owner') or ticket.get('current_owner', '')
    readme_content = readme_content.replace('{ASSIGNEE}', assignee or '')
    readme_content = readme_content.replace('{DATE}', datetime.now().strftime('%Y-%m-%d'))

    # 处理描述中的图片
    description = ticket.get('description') or ''
    if description:
        print(f"  处理{ticket_type}工单 {ticket_id} 的描述和图片...")
        description = process_description_with_images(description, ticket_folder, ticket_id, auth, headers, base_url, cookie)
    readme_content = readme_content.replace('{DESCRIPTION}', description)

    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(readme_content)

    if workspace_id:
        fetch_ticket_attachments(
            ticket_id, ticket_type, ticket_folder, workspace_id,
            api_base_url, auth, headers,
        )

    return ticket_folder


def main():
    config = load_config()
    if not config:
        return

    system_type = config['ticket_system']['type']

    if system_type != 'tapd':
        print(f"配置的工单系统类型为 {system_type}，当前脚本仅支持 TAPD")
        return

    print(f"正在从 TAPD 抓取工单...")

    # 获取认证信息
    ticket_system = config['ticket_system']
    auth = None
    headers = {}
    cookie = ticket_system.get('cookie', '')

    if 'access_token' in ticket_system and ticket_system['access_token']:
        headers['Authorization'] = f"Bearer {ticket_system['access_token']}"
    else:
        auth = (ticket_system['api_user'], ticket_system['api_password'])

    if cookie:
        print("已配置 Cookie，将用于图片下载")

    # 抓取工单
    tickets = fetch_from_tapd(config)

    if not tickets:
        print("未获取到工单")
        return

    # 收集已存在的工单ID（检查所有工单目录）
    all_existing_ids = set()
    ticket_dirs = []
    for key in ['tickets_pending', 'tickets_active', 'tickets_completed', 'tickets_shelved']:
        if key in config['paths']:
            ticket_dirs.append(config['paths'][key])

    # 兼容旧配置：即使 config.json 尚未增加 tickets_shelved，也检查默认搁置目录。
    ticket_dirs.append('工单/搁置')

    for ticket_dir in dict.fromkeys(ticket_dirs):
        existing_ids = get_existing_ticket_ids(ticket_dir)
        all_existing_ids.update(existing_ids)

    if all_existing_ids:
        print(f"\n检测到 {len(all_existing_ids)} 个已存在的工单，将进行过滤...")

    # 过滤重复工单
    tickets = filter_duplicate_tickets(tickets, all_existing_ids)

    if not tickets:
        print("所有工单已存在，无需抓取新工单")
        return

    # 过滤创建超过30天的工单
    tickets = filter_old_tickets(tickets, days=30)

    if not tickets:
        print("所有工单创建时间超过30天，无需抓取")
        return

    # 排序工单
    sorted_tickets = sort_tickets(tickets)

    # 加载模板
    ticket_template = load_template('ticket_template.md')

    # 保存工单
    output_dir = Path(config['paths']['tickets_pending'])
    output_dir.mkdir(parents=True, exist_ok=True)

    print("\n开始保存工单...")
    base_url = config['ticket_system'].get('base_url', 'https://api.tapd.cn').replace('api.tapd.cn', 'www.tapd.cn')
    api_base_url = config['ticket_system'].get('base_url', 'https://api.tapd.cn')
    workspace_id = config['ticket_system']['workspace_id']
    for ticket in sorted_tickets:
        save_ticket(
            ticket, output_dir, ticket_template, auth, headers,
            base_url, api_base_url, workspace_id, cookie,
        )

    print(f"\n工单抓取完成！共保存 {len(sorted_tickets)} 个工单到 {output_dir}")


if __name__ == "__main__":
    main()
