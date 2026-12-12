# Agent-Work

用 Markdown 管理工单，用 Python 创建任务、抓取 TAPD 需求和 Bug、生成总结与周报。可以单独使用脚本，也可以通过 `.agents/skills/` 让 AI 协助梳理需求、审查改动和归档。

## 从本地工单开始

在仓库根目录运行。创建本地工单只需 Python 3.10 或更高版本，无需 TAPD 账号。

```bash
python Script/create_local_ticket.py "增加列表导出" --priority "高" --description "导出当前筛选结果"
python Script/create_temporary_ticket.py "核对导出列" --type "临时支持" --project "示例项目"
```

- 正式工单生成在 `工单/待处理/LOCAL-YYYYMMDD-NNN_标题/`。开始时将整个目录移入 `工单/进行中/`，完成后填好 README 并移入 `工单/已完成/`。
- 临时工单生成在 `工单/临时工单/YYYY-MM-DD/`，附件放在任务的 `docs/`。更新状态后运行 `python Script/create_temporary_ticket.py --refresh --date YYYY-MM-DD`，日期使用任务创建日。
- 项目源码放在 `WorkSpace/` 下各自独立的仓库中。文档模板见 [Templates](Templates/)，提示词见 [docs](docs/)。

## 配置与扩展

运行 `python -m pip install -r requirements.txt`，首次使用时将 `Config/config.example.json` 复制为 `Config/config.json`。总结和周报只使用本地配置，无需 TAPD 凭证。

| 功能 | 用法 |
| --- | --- |
| TAPD 抓取 | 在 `Config/config.json` 中填写 `workspace_id`，使用 `access_token` 或 API 用户名和密码，调整 `filters.owner` 和 `filters.status`，运行 `python Script/fetch_tickets.py`。 |
| 生成总结 | 运行 `python Script/generate_summary.py LOCAL-20250101-001`，将示例编号替换为实际工单 ID。总结写入对应工单目录。 |
| 定位源码 | 运行 `python Script/update_verified_route.py search 关键词`。首次使用没有本地数据，维护方法见 [路由缓存说明](WorkSpace/.agent-cache/Agents.md)。 |
| 自动化测试 | `python -m unittest discover -s tests` |

为避免把认证信息发送到外站，抓取时只下载与配置的 TAPD 网页站点同源的图片，其他图片保留链接。

## 周报

自行准备 `周报/.data/团队周报模板.xlsx`，也可用 `--template` 指定文件。工作表名为 `周报`，A 到 H 列依次为序号、需求编号、工作内容、需求来源、进度、负责人、预留、备注。第 1 至 3 行为部门、标题和本周日期，第 4、18 行为表头，第 5 至 14 行和第 19 至 26 行是空白数据行，第 17 行留给下周日期。脚本会按需扩展行数。

按 [周报字段规则](.agents/skills/weekly-report-generation/references/ai-fields.md) 创建 `周报/.data/weekly_report_ai_fields.json`，为每张纳入的工单填写来源和空备注。明确指定日期，例如：

```bash
python Script/generate_weekly_report.py --week-start 2025-01-06 --week-end 2025-01-10 --next-start 2025-01-13 --next-end 2025-01-17 --strict-ai-fields
```

## 分享前检查

真实配置、工单、报表、对话导出、项目代码和路由数据只保存在本地。`.gitignore` 只能防止部分误添加，发布前还需检查暂存内容和提交历史。不要把含内部资料的分支合并到公开分支。
