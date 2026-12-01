# 使用指南

[English](usage.md) · [安装指南](install.zh-CN.md) · [首页](../README.zh-CN.md)

可在克隆目录运行以下命令，也可把脚本路径换成 Codex 配置目录里的已安装版本。在克隆目录中操作其他项目时，把 `.` 换成目标项目路径。

## 为任务选择能力

```sh
python capability_router.py route . --task "实现 Python API 功能" --no-search --json
python capability_router.py route . --task "检查浏览器网络请求" --no-search --json
python capability_router.py route . --task "生成 PDF 文件" --no-search --json
```

路由器按匹配关键词的长度选择规则，长度相同按规则顺序。未匹配关键词的代码任务可以依据项目标记或通用实现规则选择。结果中的 `task_route`、`primary_skill`、`helpers`、`plugins`、`mcp`、`missing_capabilities` 与 `verify` 分别说明所选路由、推荐能力、缺项与验证方式。已配置的 MCP 可能还需要在 Codex 中启动或认证。CodeGraph 与 Chrome DevTools 只有在项目配置中声明且启用时才会被选中。

Hook 使用离线路由，在本机能力匹配时注入最多三项提示，由 Codex 决定是否采用。冷缓存查询如果超过 Hook 的两秒路由时限，本轮可能没有提示。手动路由允许更长的查询时间。

## 查看清单及刷新缓存

```sh
python capability_router.py inventory .
python capability_router.py inventory . --refresh-plugin-inventory
```

`inventory` 列出扫描发现的 Skill、已安装插件及全局和项目配置中的 MCP 条目。它反映本机发现与配置状态，工具是否可用还取决于 Codex 会话。

插件清单保存在 Codex 配置目录的 `capability-router/cache/plugin-inventory.json`。在 `capability-router/routes.json` 的 `cache.plugin_inventory_ttl_seconds` 调整默认 60 秒的有效期，设为 `0` 可跳过缓存读写。刷新失败后，过期清单还可使用 `cache.plugin_inventory_stale_if_error_seconds` 指定的时间，默认 300 秒。每次运行都会读取配置。安装或变更插件后，可在 `route` 和 `inventory` 使用 `--refresh-plugin-inventory`。

`plugin_inventory_cache` 的返回值包括 `hit`（命中）、`refreshed`（已刷新）、`refreshed-uncached`（已查到清单，写入失败）、`disabled`（已关闭缓存）、`stale`（使用过期清单）和 `unavailable`（查询不可用）。查询不可用时，空清单无法判断本机是否已安装插件。

## 搜索缺失能力

```sh
python capability_router.py search skill "python testing"
python capability_router.py search mcp "code graph"
python capability_router.py search plugin "pdf"
python capability_router.py route . --task "生成 PDF 文件" --search --json
```

Skill 通过 `npx` 调用 Skills CLI，MCP 通过 MCP Registry 搜索，插件搜索使用 Codex CLI 提供的目录。搜索词会发往对应服务。`route --search` 会根据缺失能力的 ID 生成搜索词。核对候选后，使用对应 Agent 的流程安装或启用。

## 自定义规则和项目 Skill 范围

在 Codex 配置目录中编辑 `capability-router/routes.json`，可参考[默认规则](../routes/default.json)。一条规则包含 `id`、`terms`，可选 `primary`、`helpers`、`plugins`、`mcp`、`cli`、`verify` 和 `project_signals`。在顶层 `project_signals` 定义项目标记文件，再在规则的 `project_signals` 对象中引用信号名，用于没有关键词匹配时的代码任务。标记文件相对于项目根目录。同一 Codex 配置目录下的项目共用规则文件。要加回周报或简历路由，将 [custom-routes.json](../examples/custom-routes.json) 的条目合并到 `routes` 数组，并单独安装对应 Skill。

在可信项目里先预览路由，再按需运行显式写入命令：

```sh
python capability_router.py route . --task "实现 Python API 功能" --apply --no-search --json
```

`--apply` 将选中的用户 Skill 复制到 `.agents/skills/`，写入 `.codex/task-route.json`，并在 `.codex/config.toml` 创建或更新由路由器管理的配置块。该配置块会限定发现范围，包括禁用它管理的未选中 Skill 路径。新增目录预算设置时采用默认值。没有可用 Skill 时会跳过项目写入。不同 Codex 版本对项目级 Skill 设置的支持有差异，请在会话中核对实际生效范围。在共享仓库运行前保留备份或使用 Git 记录差异。撤销时恢复之前的项目配置，只移除命令生成的副本或路由记录。

## 记录已验证的重复工作

```sh
python capability_router.py record . python-api example-turn-01 passed
python capability_router.py record . python-api example-turn-02 passed
```

同类任务统一用一个名称，每次验证成功为它提供不同的轮次 ID。试用时可以使用示例 ID。只有 `passed` 参与统计。同一项目第二次验证成功时会建议项目级 Skill，同类任务在两个项目中出现时会提示可考虑全局 Skill。本地的 `capability-router/history.jsonl` 存储项目路径哈希、标准化的类型名和轮次 ID。如果反复执行的步骤依赖结构化实时数据或受控操作，可再评估是否适合提供 MCP 接口。

能调用 Shell 的其他 Agent 也可以运行离线 `route` 命令，解析 JSON 并将建议映射到自身可用工具。
