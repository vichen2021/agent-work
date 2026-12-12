# -*- coding: utf-8 -*-
"""
从 Codex 本地 rollout JSONL 中还原一个 thread 的完整对话上下文。

用法:
    python extract_codex_thread.py <threadId> [outdir]

产出:
    <outdir>/codex_thread_<threadId>.md    人读（按 section 分段）
    <outdir>/codex_thread_<threadId>.json  机读（含工具调用与输出）

依赖: 仅标准库。
"""
import sys
import os
import json
import glob
import re

# 会话根目录：优先 CODEX_HOME，其次 ~/.codex
CODEX_HOME = os.environ.get('CODEX_HOME') or os.path.join(os.path.expanduser('~'), '.codex')
SEARCH_ROOTS = [
    os.path.join(CODEX_HOME, 'sessions'),
    os.path.join(CODEX_HOME, 'archived_sessions'),
]

SECRET_PATTERNS = [
    (re.compile(r'(sk-[A-Za-z0-9_\-]{12,})'), 'sk-***REDACTED***'),
    (re.compile(r'(gh[pousr]_[A-Za-z0-9]{16,})'), 'gh*_***REDACTED***'),
    (re.compile(r'(AKIA[0-9A-Z]{12,})'), 'AKIA***REDACTED***'),
    (re.compile(r'(?i)(authorization:\s*bearer\s+)[^\s"\']+'), r'\1***REDACTED***'),
    (re.compile(r'(?i)("?(?:api[_-]?key|access[_-]?token|secret|password|passwd|pwd)"?\s*[:=]\s*")([^"]{6,})(")'),
     r'\1***REDACTED***\3'),
    (re.compile(r'(?i)((?:mysql|postgres|postgresql|mongodb|redis)://[^:/\s]+:)([^@/\s]+)(@)'),
     r'\1***REDACTED***\3'),
    (re.compile(r'\b((?:10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3})\b'), '***INTERNAL_IP***'),
]


def redact(s):
    for pat, rep in SECRET_PATTERNS:
        s = pat.sub(rep, s)
    return s


def clip(s, n):
    if s is None:
        return ''
    s = redact(str(s))
    return s if len(s) <= n else s[:n] + '\n...[truncated {} chars]'.format(len(s) - n)


def find_rollouts(thread_id):
    """按 threadId 子串搜索全部会话文件。一个 thread 常有多个（原始 + 续接/fork）。"""
    hits = []
    for root in SEARCH_ROOTS:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                if f.endswith('.jsonl') and thread_id in f:
                    hits.append(os.path.join(dirpath, f))
    # 兜底：整个 CODEX_HOME 浅层再扫一遍（应对自定义目录结构）
    if not hits and os.path.isdir(CODEX_HOME):
        for dirpath, _dirs, files in os.walk(CODEX_HOME):
            for f in files:
                if f.endswith('.jsonl') and f.startswith('rollout-') and thread_id in f:
                    hits.append(os.path.join(dirpath, f))
    return sorted(hits)


def parse(path):
    """返回 (meta, events)。events 含 user/agent/turn_final/tool_call/tool_out/turn_aborted。"""
    meta = {}
    events = []
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            ts = o.get('timestamp')
            pl = o.get('payload')
            if not isinstance(pl, dict):
                continue
            t = pl.get('type')

            if t is None:  # session_meta
                meta.update({
                    'session_id': pl.get('session_id'),
                    'cwd': pl.get('cwd'),
                    'originator': pl.get('originator'),
                    'cli_version': pl.get('cli_version'),
                    'model_provider': pl.get('model_provider'),
                    'timestamp': pl.get('timestamp'),
                })
                continue

            if t == 'message':
                texts = [c.get('text', '') for c in (pl.get('content') or []) if isinstance(c, dict)]
                events.append({'ts': ts, 'kind': 'message', 'role': pl.get('role'),
                               'phase': pl.get('phase'), 'text': '\n'.join(texts), 'src': path})

            elif t == 'function_call':
                try:
                    args = json.loads(pl.get('arguments') or '{}')
                except Exception:
                    args = {'_raw': pl.get('arguments')}
                events.append({'ts': ts, 'kind': 'tool_call', 'name': pl.get('name'),
                               'args': args, 'call_id': pl.get('call_id'), 'src': path})

            elif t == 'function_call_output':
                events.append({'ts': ts, 'kind': 'tool_out', 'call_id': pl.get('call_id'),
                               'output': pl.get('output'), 'src': path})

            elif t == 'item_completed':
                item = pl.get('item') or {}
                it = item.get('type')
                if it in ('UserMessage', 'AgentMessage'):
                    texts = [c.get('text', '') for c in (item.get('content') or []) if isinstance(c, dict)]
                    events.append({'ts': ts, 'kind': 'user' if it == 'UserMessage' else 'agent',
                                   'text': '\n'.join(texts), 'turn_id': pl.get('turn_id'), 'src': path})

            elif t == 'task_complete':
                events.append({'ts': ts, 'kind': 'turn_final', 'text': pl.get('last_agent_message'),
                               'turn_id': pl.get('turn_id'), 'src': path})

            elif t == 'turn_aborted':
                events.append({'ts': ts, 'kind': 'turn_aborted', 'turn_id': pl.get('turn_id'),
                               'reason': pl.get('reason'), 'src': path})

    return meta, events


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    thread_id = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else os.path.dirname(os.path.abspath(__file__))
    os.makedirs(outdir, exist_ok=True)

    files = find_rollouts(thread_id)
    if not files:
        print('NOT_FOUND', thread_id)
        print('已搜索:', [r for r in SEARCH_ROOTS if os.path.isdir(r)])
        return 1

    all_events, metas = [], []
    for f in files:
        m, ev = parse(f)
        m['file'] = f
        metas.append(m)
        all_events.extend(ev)

    all_events.sort(key=lambda e: (e.get('ts') or '', files.index(e['src'])))

    lines = []
    A = lines.append
    A('# Codex Thread 上下文还原')
    A('')
    A('- threadId: `{}`'.format(thread_id))
    A('- rollout 文件数: {}'.format(len(files)))
    for m in metas:
        A('  - `{}`  cwd=`{}`  originator=`{}`  cli=`{}`'.format(
            m['file'], m.get('cwd'), m.get('originator'), m.get('cli_version')))
    A('- 事件总数: {}'.format(len(all_events)))
    A('')

    A('## 用户消息（全量）')
    A('')
    ui = 0
    for e in all_events:
        if e['kind'] == 'user':
            ui += 1
            A('### U{}  {}  turn={}'.format(ui, e.get('ts'), e.get('turn_id')))
            A('```text')
            A(clip(e['text'], 4000))
            A('```')
            A('')

    A('## 助手每轮最终结论（task_complete.last_agent_message）')
    A('')
    ai = 0
    for e in all_events:
        if e['kind'] == 'turn_final':
            ai += 1
            A('### A{}  {}  turn={}'.format(ai, e.get('ts'), e.get('turn_id')))
            A('```text')
            A(clip(e['text'], 12000))
            A('```')
            A('')

    A('## 工具调用索引')
    A('')
    calls = {}
    for e in all_events:
        if e['kind'] == 'tool_call':
            calls[e.get('call_id')] = e
    A('共 {} 次工具调用。'.format(len(calls)))
    A('')
    for cid, e in calls.items():
        a = e['args']
        brief = ''
        if isinstance(a, dict):
            keys = ('cmd', 'command', 'path', 'file_path', 'filePath', 'target', 'query', 'pattern', 'threadId')
            brief = ' | '.join('{}={}'.format(k, clip(a[k], 300)) for k in keys if k in a)
            if not brief:
                brief = clip(json.dumps(a, ensure_ascii=False), 300)
        A('- `{}`  `{}`'.format(e.get('name'), brief))
    A('')

    A('## 工具输出（按调用顺序，已截断/脱敏）')
    A('')
    for cid, e in calls.items():
        out = next((o for o in all_events if o['kind'] == 'tool_out' and o.get('call_id') == cid), None)
        A('### {}  ({})'.format(e.get('name'), cid))
        A('```text')
        A(clip(out['output'], 1500) if out else '(无输出)')
        A('```')
        A('')

    ab = [e for e in all_events if e['kind'] == 'turn_aborted']
    if ab:
        A('## 中断记录')
        for e in ab:
            A('- {} turn={} reason={}'.format(e.get('ts'), e.get('turn_id'), e.get('reason')))
        A('')

    out = os.path.join(outdir, 'codex_thread_{}.md'.format(thread_id))
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))

    with open(out.replace('.md', '.json'), 'w', encoding='utf-8') as fh:
        json.dump({'threadId': thread_id, 'files': files, 'metas': metas, 'events': all_events},
                  fh, ensure_ascii=False, indent=1)

    print('OK', out, os.path.getsize(out), 'bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main())
