# Verified Route Cache

这里维护 AI 读取的短路由表，用来快速定位候选项目、文件和调用链。

唯一缓存文件：`WorkSpace/.agent-cache/verified-routes.jsonl`。下面的命令从工作台根目录执行。缓存和备份仅保存在本地，不提交实际项目的路径、业务字段或工单数据。

缓存不是证据库，也不是历史 README 摘要库。它只告诉 AI：

- 当前需求可能属于哪类链路
- 优先打开哪些源码文件
- 用哪些字符串复核链路是否仍有效
- 有哪些容易误判的点

缓存不能替代当前源码复核。

## 读取规则

- 开始代码修改或工单梳理前，先用需求关键词搜索 `verified-routes.jsonl`。
- 命中后只读取短字段：`id`、`title`、`tags`、`route_type`、`project`、`open`、`check`、`warn`。
- 先判断 `route_type` 是否符合当前需求类型，例如 `list_page`、`detail_page`、`filter`、`export`、`backend_query`。
- 优先打开 `open` 指定的 2-3 个关键文件做最小源码复核。
- 使用 `check` 在当前源码中复核入口、接口、DTO、数据源等关键锚点是否仍存在。
- 阅读 `warn`，避免把相邻链路当成当前需求链路。
- `open` 或 `check` 不匹配时，再扩大项目级或全局搜索，不沿用旧结论。

首次使用没有缓存时按未命中处理，先查历史工单和当前代码。搜索时多个关键词必须同时匹配；没有结果时可以减少关键词：

```powershell
python Script/update_verified_route.py search 列表 导出 --limit 5
python Script/update_verified_route.py search 导出 --limit 5
```

## 字段标准

每条 route 只维护以下字段。以下是虚构的列表导出示例；实际记录必须按源码复核结果填写，不能直接把示例当成已验证链路：

```json
{
  "id": "route.demo.export",
  "status": "active",
  "title": "示例列表导出",
  "tags": ["列表", "导出"],
  "route_type": ["list_page", "export"],
  "project": ["WorkSpace/web", "WorkSpace/api"],
  "open": ["WorkSpace/web/src/ItemList.vue", "WorkSpace/api/src/ItemController.java"],
  "check": ["exportItems", "/items/export", "ItemFilter"],
  "warn": ["导出使用当前筛选条件，不是详情页下载。"],
  "updated_at": "2025-01-02"
}
```

- `route_type`：链路类型；无法确认时填 `["unknown"]`。
- `title`：只写业务短标题，不写“工单 #编号”、R 号或完整工单标题。
- `project`：候选项目目录。
- `open`：命中后优先打开的关键文件，控制在 2-3 个。
- `check`：可直接 `rg` 复核的关键字符串，控制在 3-8 个。
- `warn`：方向性提醒，例如 oldcode、详情页/列表页差异、缓存粒度不足。

不要把历史 README 摘要、长 `route_notes`、大量 `verified_locations` 写回缓存。

## 写入脚本

写入或更新缓存必须使用脚本，不要手写编辑 JSONL。新增时将完整的单条 JSON 对象放入当前工单的 `docs/_tmp/route.json`，将下方路径替换为实际路径。局部更新只适用于已有 ID，示例中的 ID 和提示也要换成已复核的值。

```powershell
# 新增或完整替换：必须提供完整对象
python Script/update_verified_route.py upsert --route-file "工单/进行中/工单ID_标题/docs/_tmp/route.json" --slim

# 局部更新：只修改已有记录的指定字段，并刷新日期（PowerShell 7.3+）
python Script/update_verified_route.py upsert --id route.demo.export --fields-json '{"warn":["仅适用于列表导出。"]}' --touch --slim

python Script/update_verified_route.py validate --strict
```

- `validate`：校验 JSONL 可解析、ID 不重复。
- `validate --strict`：校验所有 route 是否符合短路由表字段。
- `search`：只输出短字段，避免整行 JSONL 浪费 token。
- `slim`：把旧格式缓存重写为短路由表。
- `upsert --slim`：更新或追加时自动规范化为短路由表。
- 已有缓存文件时，脚本默认在写入前备份 `verified-routes.jsonl`。首次写入会创建目录和缓存文件。
- 写入后必须再次执行 `validate --strict`。

## 复核规则

- 行号只来自当前实际打开并复核过的源码，不写入缓存。
- 缓存只负责定位，不负责证明。
- 当前源码入口、文件或 `check` 失效时，应更新该 route 的 `open`、`check`、`warn`，或将 `status` 标记为 `deprecated` 并说明原因。
