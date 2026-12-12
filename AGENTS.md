# Agent-Work 协作约定

使用中文维护工单与文档。路径和命令均以仓库根目录为基准，初始化见 [README](README.md)。

## 工单处理

1. 开始前按编号和标题检索已有记录。正式工单由 `Script/fetch_tickets.py` 或 `Script/create_local_ticket.py` 创建，不手写编号。无正式需求的单点支持使用 `Script/create_temporary_ticket.py`。
2. 正式工单按待处理、进行中、已完成流转。梳理需求、完成整理和主动审查分别使用 `ticket-requirement-readme`、`ticket-completion-readme` 和 `ticket-review` 技能。
3. 临时工单保留在创建日目录，状态使用进行中、已完成、已取消。记录任务说明、处理过程、修改清单和验证结果，完成后刷新创建日索引。
4. 附件放在工单 `docs/` 内，临时文件放在 `docs/_tmp/`。完成前先保留交付物和验证证据，核对引用，再清理该临时目录。
5. 生成周报按 `weekly-report-generation` 规则准备来源字段，保留空备注并使用 `--strict-ai-fields`。只有用户明确要求更新 TAPD 且指定目标状态时才调用 `tapd-update-status` 写入，随后回查。

## 开发与隐私

- 处理项目代码前，读取 [工作区约定](WorkSpace/AGENTS.md) 和对应项目规则。先检索已有实现，复用现有能力，验证改动并如实报告未验证项。
- 搜索本地路由缓存后，必须复核当前源码。只用 `Script/update_verified_route.py` 维护缓存，写入后运行 `validate --strict`。
- 不提交未获授权的改动，不覆盖他人工作。真实配置、用户信息、内部链接、工单、报表、对话记录和项目代码只保存在本地。公开示例使用虚构数据。
