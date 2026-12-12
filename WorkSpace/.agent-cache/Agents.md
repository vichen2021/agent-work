# Verified Route Cache

这里维护 AI 读取的短路由表，用来快速定位候选项目、文件和调用链。

唯一缓存文件：`verified-routes.jsonl`。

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

推荐读取命令：

```powershell
python Script\update_verified_route.py search 关键词1 关键词2 --limit 5
```

## 字段标准

每条 route 只维护以下字段：

```json
{
  "id": "route.xxxx",
  "status": "active",
  "title": "业务短标题",
  "tags": ["项目", "业务关键词"],
  "route_type": ["list_page", "filter"],
  "project": ["WorkSpace\\项目"],
  "open": ["WorkSpace\\项目\\关键文件1"],
  "check": ["接口路径", "方法名", "数据表"],
  "warn": ["容易误判的点"],
  "updated_at": "YYYY-MM-DD"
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

写入或更新缓存必须使用脚本，不要手写编辑 JSONL：

```powershell
python Script\update_verified_route.py validate
python Script\update_verified_route.py upsert --id route.xxxx --fields-json '{...}' --touch --slim
```

- `validate`：校验 JSONL 可解析、ID 不重复。
- `validate --strict`：校验所有 route 是否符合短路由表字段。
- `search`：只输出短字段，避免整行 JSONL 浪费 token。
- `slim`：把旧格式缓存重写为短路由表。
- `upsert --slim`：更新或追加时自动规范化为短路由表。
- 脚本会在写入前自动备份 `verified-routes.jsonl`。
- 写入后必须再次执行 `validate --strict`。

## 复核规则

- 行号只来自当前实际打开并复核过的源码，不写入缓存。
- 缓存只负责定位，不负责证明。
- 当前源码入口、文件或 `check` 失效时，应更新该 route 的 `open`、`check`、`warn`，或将 `status` 标记为 `deprecated` 并说明原因。
