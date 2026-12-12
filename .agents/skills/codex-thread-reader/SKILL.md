---
name: codex-thread-reader
description: 读取 Codex 任务（对话上下文）。当用户给出 `codex://threads/<uuid>` 链接、threadId，或要求「读取/总结/整理/补录某个 Codex 任务」「导出 Codex 对话上下文」时触发。也用于 `工单/临时工单/` 补录流程中需要提取 Codex 任务上下文的场景。通过直接解析本机 `~/.codex` 下的 rollout JSONL 还原完整对话，无需也无法使用 Codex MCP。
---

# 读取 Codex 任务上下文

## 核心事实（先读这段，避免走弯路）

`codex://threads/<uuid>` 是 Codex 桌面深链接，**不是 HTTP URL，不能 GET**。但也**不需要** `mcp__codex_app__read_thread`：

- 该 MCP 工具在本地环境实测返回 `unsupported call: mcp__codex_app__read_thread`，不可用。
- **可靠路径：直接解析本机 rollout 文件。** 这是离线、只读、不依赖 Codex App 运行状态的方案。

### 存储位置

```
~/.codex/sessions/YYYY/MM/DD/rollout-<ISO时间>-<threadId>.jsonl            # 原始会话
~/.codex/sessions/YYYY/MM/DD/rollout-<ISO时间>-<threadId>_<新uuid>.jsonl   # 续接会话（同一 threadId！）
~/.codex/archived_sessions/rollout-*.jsonl                                # 已归档
~/.codex/session_index.jsonl                                              # threadId → thread_name 索引
```

根目录遵循 `CODEX_HOME` 环境变量，未设置时为 `~/.codex`。

**关键坑（必读）**：一个 thread 往往对应**多个** rollout 文件（续接 / fork / 归档）。必须按 `threadId` 子串在 `sessions/` 与 `archived_sessions/` 全目录搜索并按时间戳合并；**只读一个文件会丢掉后半段对话**，导致把已完成的工作误判为未完成。脚本已处理此逻辑。

## 执行步骤

### 1. 定位文件

优先直接运行脚本（它自己会全目录搜索）。需要人工确认时用 Glob 搜 `**/rollout-*.jsonl`，或 Grep 搜 threadId。

### 2. 解析

```bash
python .agents/skills/codex-thread-reader/extract_codex_thread.py <threadId> <outdir>
```

产出：
- `<outdir>/codex_thread_<threadId>.md` — 人读，按 section 分段
- `<outdir>/codex_thread_<threadId>.json` — 机读，含全部事件与工具调用

### 3. 读取要点

文件常达数百 KB，**不要整读**。按 section 头定位后分段读，优先级从高到低：

1. `## 助手每轮最终结论` ← **信息密度最高，先读这个**
2. `## 用户消息（全量）` ← 还原用户真实诉求与追问
3. `## 中断记录` ← 判断哪些轮次未闭环
4. `## 工具调用索引` ← 还原实际执行了哪些命令、碰了哪些文件
5. `## 工具输出` ← 仅在需要核对具体验证结果时读

### 4. 输出结构化摘要

默认按此格式交付：

```
## 任务目标
## 已完成工作（按时间顺序，标注哪些是 Codex 自报、哪些有命令输出佐证）
## 涉及文件（按仓库分组）
## 验证结果（命令 + 结果）
## 当前风险与注意事项
## 建议的下一步
```

**必须显式标注未闭环项**：`turn_aborted` 的轮次、或用户提出但无 `task_complete` 的问题，属于「未闭环」，不得写成已完成。

## JSONL 记录结构（排障时参考）

顶层 `{timestamp, type, payload}`，`type` ∈ `session_meta` / `response_item` / `event_msg` / `turn_context` / `world_state` / `token_usage_record`。

| payload.type | 含义 |
| :--- | :--- |
| `message` | role = user / developer / assistant，正文在 `content[].text`；assistant 带 `phase`（commentary / final_answer） |
| `function_call` | `name` + `arguments`（JSON 字符串）+ `call_id` |
| `function_call_output` | `call_id` + `output` |
| `item_completed` | `item.type` = UserMessage / AgentMessage / … |
| `task_complete` | `last_agent_message` = 该轮最终结论 |
| `turn_aborted` | 该轮被中断 |
| `thread_settings_applied` | 模型、cwd、审批策略 |

**只看 `message` 会漏掉用户输入**——用户消息主要落在 `item_completed.item.type=UserMessage`，两处都要取。脚本已同时处理。

## 注意事项

1. **脱敏**：脚本已过滤 `sk-*` / `gh*_*` / `AKIA*` / Bearer token / `key=value` 形式的密钥 / 内网 IP。原始 JSONL 里可能存在完整环境变量，**不要把原始 JSONL 直接交给外部模型**。
2. **时序**：记录按 `newest_first` 存储，脚本已按 timestamp 重排；同秒事件用文件内行序兜底。
3. **不要用旧工具输出推断当前源码状态**。工具输出是历史快照；需要现状就读仓库源码或重跑命令。
4. **编码**：Windows 下部分工具输出是 GBK 被按 UTF-8 读入，会出现乱码段（如 `## ��Ŀ����`）。不影响结论，但全文检索会漏。
5. **归档会话**：`archived_sessions/` 下文件名不含日期目录，但同样带 threadId，务必一并搜。
6. **只读**：本 Skill 只读，不写入、不修改 `~/.codex` 下任何文件。

## 关联

- 用户提供 `codex://threads/...` 要求补录时，先读取指定对话，提取标题、类型、提出人、涉及项目、任务说明、实际修改和验证结果，再创建或更新临时工单；上下文未明确的信息填「未填写」，不得猜测。导出内容仅保存在本地，不随仓库发布。
