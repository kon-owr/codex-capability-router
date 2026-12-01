# Codex 能力路由器

[English](README.md) · [安装指南](docs/install.zh-CN.md) · [使用指南](docs/usage.zh-CN.md)

一个本地 Python 路由器，根据任务和项目特征推荐 Codex 的 Skill、插件和 MCP。可手动运行并读取 JSON，也可启用 Codex 提交提示词时触发的 Hook，自动获得简短建议。

## 背景

Agent 的能力会随使用不断累积。验证网页、分析代码影响范围、生成表格，各自需要的工具不同。这个项目源于一套本机 Codex 配置，用来把建议缩小到当前任务，并省去每次提交提示词时重复查询插件清单的开销。

路由器匹配中英文任务关键词，并检查 `pyproject.toml`、`package.json` 等项目文件。随后核对可发现的 Skill、已启用插件和已配置 MCP，建议一个主 Skill、最多两个辅助 Skill 及相关工具。Codex 根据任务决定实际调用。能力缺失时可以显式搜索，短期磁盘缓存允许不同 Hook 进程复用插件清单。

```mermaid
flowchart LR
    A["任务与项目目录"] --> B["匹配规则与项目特征"]
    C["Skill、已安装插件、MCP 配置"] --> D["检查能力可用性"]
    B --> D
    D --> E["CLI JSON 或简短的 Codex Hook 提示"]
    D --> F["按需搜索缺失能力"]
```

## 快速开始

安装 Git 和 Python 3.11 或更新版本。系统使用 `python3` 时，将下列命令的 `python` 换成 `python3`。

```sh
git clone https://github.com/kon-owr/codex-capability-router.git
cd codex-capability-router
python install.py --with-hook
python capability_router.py inventory .
python capability_router.py route . --task "生成 PDF 文件" --no-search --json
```

需要自动建议时，打开新的本地 Codex 会话，在 CLI 中用 `/hooks` 查看并信任该 Hook。只需要手动路由时运行 `python install.py`。各系统的命令和验证提示词见[安装指南](docs/install.zh-CN.md)。

## 兼容性

| Agent 或运行环境 | 支持方式 | 验证情况 |
| --- | --- | --- |
| Codex CLI | 本地 `UserPromptSubmit` Hook 和手动 CLI | 已用本地 Codex CLI 实测清单查询，发布版 Hook 协议已直接测试 |
| 支持本地 Hook 的 Codex 桌面会话 | 会话使用对应 Codex 配置目录时可使用同一 Hook | 需要信任 Hook 并使用对应配置目录；尚未通过桌面客户端验证发布版提示注入 |
| Claude Code、Cursor 等 Agent | 能运行 Python 的 Agent 可手动调用路由 CLI 并读取 JSON | 手动接口，各 Agent 的专用集成未测试 |
| Windows | Python 3.11 或更新版本 | 本机 Python 3.14 实测，纳入 CI 矩阵 |
| macOS、Linux | Python 3.11 或更新版本 | CI 已定义 Python 3.11 和 3.14 矩阵，托管运行待执行 |
| WSL | 使用发行版内的 Linux Python 与 Codex 环境 | 按 Linux 可移植设计，WSL 与桌面互操作未实测 |

Python 依赖均来自标准库。枚举和搜索插件需要支持相应 `codex plugin list` 参数的 Codex 可执行文件。在线搜索 Skill 还需要提供 `npx` 的 Node.js/npm。

[MIT 许可证](LICENSE)
