#!/usr/bin/env python3
"""查询、预览或更新 TAPD Story/Bug 状态，更新后回查。"""

import argparse
import json
from pathlib import Path
import sys

import requests


class TapdError(Exception):
    pass


def request_api(session, method, url, values):
    try:
        response = session.request(
            method, url, timeout=30,
            **({'params': values} if method == 'GET' else {'data': values}),
        )
        if not response.ok:
            raise TapdError(f'HTTP {response.status_code}；请检查接口权限或参数。')
        payload = response.json()
    except requests.RequestException:
        raise TapdError('网络请求失败或超时；若已发起写入，请先只读回查，不要直接重试。') from None
    except ValueError:
        raise TapdError('接口返回非 JSON 数据，结果无法确认。') from None
    if not isinstance(payload, dict) or payload.get('status') != 1:
        info = payload.get('info', '未知错误') if isinstance(payload, dict) else '无效返回结构'
        raise TapdError(f'TAPD 业务失败：{info}')
    return payload.get('data')


def get_items(session, url, params, key):
    data = request_api(session, 'GET', url, params)
    if not isinstance(data, list):
        raise TapdError('工单查询返回结构异常。')
    items = []
    for entry in data:
        if not isinstance(entry, dict) or not isinstance(entry.get(key), dict):
            raise TapdError('工单查询条目结构异常。')
        items.append(entry[key])
    return items


def run(args):
    if args.apply and (not args.id or not args.status):
        raise TapdError('--apply 必须同时指定 --id 和 --status。')
    if args.title and args.status:
        raise TapdError('标题查询仅用于定位候选工单，请取得完整 ID 后再预览或修改状态。')
    config = json.loads(args.config.read_text(encoding='utf-8-sig'))['ticket_system']
    base_url = config.get('base_url', 'https://api.tapd.cn').rstrip('/')
    workspace = args.workspace_id or config.get('workspace_id')
    if not workspace:
        raise TapdError('缺少 workspace_id。')
    with requests.Session() as session:
        if config.get('access_token'):
            session.headers['Authorization'] = 'Bearer ' + config['access_token']
        elif config.get('api_user') and config.get('api_password'):
            session.auth = (config['api_user'], config['api_password'])
        else:
            raise TapdError('配置缺少 TAPD API 认证。')
        states = request_api(session, 'GET', base_url + '/workflows/status_map',
                             {'workspace_id': workspace, 'system': args.type})
        if not isinstance(states, dict) or not all(isinstance(v, str) for v in states.values()):
            raise TapdError('状态映射返回结构异常。')
        print(json.dumps({'workspace_id': workspace, 'type': args.type, 'states': states}, ensure_ascii=False))
        key = 'Story' if args.type == 'story' else 'Bug'
        title_key = 'name' if args.type == 'story' else 'title'
        url = base_url + ('/stories' if args.type == 'story' else '/bugs')
        params = {'workspace_id': workspace, 'fields': f'id,{title_key},status'}
        if args.title:
            page = 1
            while True:
                items = get_items(session, url, {**params, title_key: f'%{args.title}%', 'page': page, 'limit': 100}, key)
                for item in items:
                    print(json.dumps(item, ensure_ascii=False))
                if len(items) < 100:
                    return
                page += 1
                if page > 100:
                    raise TapdError('候选超过查询上限，请缩小标题范围。')
        params['id'] = args.id
        items = get_items(session, url, params, key)
        if len(items) != 1 or str(items[0].get('id')) != args.id:
            raise TapdError('工单未唯一匹配指定 ID，停止操作。')
        item = items[0]
        print(json.dumps({'ticket': item}, ensure_ascii=False))
        if not args.status:
            return
        candidates = [code for code, label in states.items() if args.status in (code, label)]
        if len(candidates) != 1:
            raise TapdError('目标状态未唯一匹配当前工作流，请使用状态映射中的内部值。')
        target = candidates[0]
        print(json.dumps({'from': item.get('status'), 'to': target, 'target_label': states[target],
                          'mode': 'apply' if args.apply else 'preview'}, ensure_ascii=False))
        if not args.apply:
            return
        if item.get('status') == target:
            print('当前已为目标状态，只读确认完成，未重复写入。')
            return
        request_api(session, 'POST', url, {'workspace_id': workspace, 'id': args.id, 'status': target})
        verified = get_items(session, url, params, key)
        if len(verified) != 1 or str(verified[0].get('id')) != args.id or verified[0].get('status') != target:
            raise TapdError('写入已返回成功，但回查未确认目标状态；停止操作，请只读核查。')
        print(json.dumps({'verified': True, 'ticket': verified[0], 'status_label': states[target]}, ensure_ascii=False))


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path(__file__).resolve().parents[4] / 'Config' / 'config.json')
    parser.add_argument('--type', choices=('story', 'bug'), required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--id', help='完整 TAPD API ID，不是 R 编号')
    selection.add_argument('--title', help='标题关键字或 R 编号，只读查询')
    parser.add_argument('--workspace-id')
    parser.add_argument('--status', help='工作流状态中文名称或内部值')
    parser.add_argument('--apply', action='store_true', help='执行用户已授权的更新，默认仅查询/预览')
    args = parser.parse_args()
    try:
        run(args)
    except (TapdError, OSError, ValueError, KeyError) as exc:
        print(f'错误：{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
