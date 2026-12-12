---
name: tapd-update-status
description: 查询或更新 TAPD 需求、Bug 的工作流状态，并回查验证。用户要求将指定 TAPD 工单设为已实现、已验证、已解决等状态时使用；不用于仅修改本地工单状态或开发功能。
---

# TAPD 工单状态更新

使用本 Skill 的 `scripts/update_status.py`，复用项目根目录 `Config/config.json` 中的 API 地址、认证和 workspace_id。禁止输出令牌、密码、Cookie 或完整配置；不需要浏览器登录。

## 执行流程

1. 确定工单类型（story / bug）、工单 ID 和目标状态。TAPD URL 内的长数字是 API ID，`Rxxxx` 是业务需求编号，不能直接充当 API ID。截图框选或标题可用来查找候选工单。
2. 先执行只读查询，核对标题、当前状态以及目标状态映射。标题查询结果不唯一时，先明确目标，不批量修改。URL 指向的 workspace_id 应通过参数传入，不能盲用默认项目。
3. 用户已明确要求修改指定工单及目标状态，且查询唯一匹配时，直接使用 `--apply` 执行，不重复询问。仅询问能力、仅提供截图、仅本地归档或开发完成不代表授权修改 TAPD；缺少必要目标时先澄清。
4. 脚本通过 POST `/stories` 或 `/bugs` 只写入 workspace_id、id、status，再 GET 同一工单验证。确认 API 业务成功且回查状态一致后，才能报告完成。
5. 更新超时、失败或回查不一致时停止，不盲目重试写入，不切换到其他状态绕过工作流限制。写入结果不确定时先只读查询，再决定后续动作。报告 TAPD 返回的失败原因；权限或必填字段问题不得猜测填值。

只更新用户指定工单及字段，不顺带关闭其他工单、提交源码、修改本地 README 或启用自动同步。将 Bug 设为“已验证”只是更新流程状态，不代表本次进行了功能测试。

## 命令

以下命令在 Agent-Work 根目录执行；脚本也可通过绝对路径从任意目录运行。

```powershell
# 按完整 API ID 查询工单和实时状态映射（只读）
python .agents/skills/tapd-update-status/scripts/update_status.py --type story --id STORY_ID --workspace-id WORKSPACE_ID

# 按标题或 R 编号查询候选工单（只读，不支持直接写入）
python .agents/skills/tapd-update-status/scripts/update_status.py --type bug --title R10003

# 预览变更，目标状态可传中文名称或内部状态值
python .agents/skills/tapd-update-status/scripts/update_status.py --type bug --id BUG_ID --status 已验证

# 用户已授权的状态更新，并回查确认
python .agents/skills/tapd-update-status/scripts/update_status.py --type bug --id BUG_ID --status 已验证 --apply
```

标题查询分页读取，输出候选 ID 后再按 ID 查询或更新。默认配置为从脚本位置定位的项目 `Config/config.json`，可用 `--config` 指定其他配置。

状态映射示例：需求 `resolved` = 已实现；Bug `resolved` = 已解决、`verified` = 已验证。它们仅是参考，每次执行必须以对应项目及工单类型的 GET `/workflows/status_map` 返回值为准，不能混用需求和 Bug 的状态。

## 结果回复

简短说明工单编号或标题、原状态、目标状态和回查结果。失败或结果不确定时如实说明，不把 HTTP 200 当作业务成功。
