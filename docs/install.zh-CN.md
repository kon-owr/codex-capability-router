# 安装指南

[English](install.md) · [使用指南](usage.zh-CN.md) · [首页](../README.zh-CN.md)

## 前置条件

- Python 3.11 或更新版本，以及 Git。路由器使用 Python 标准库。
- 自动提示需要支持命令 Hook 的本地 Codex CLI 或桌面会话。查询插件清单需要 Codex 支持 `codex plugin list --json`，可选的市场搜索使用 `codex plugin list --available --json`。
- 只有可选的 `search skill` 命令需要 Node.js/npm。

Windows 上先在 `LOCALAPPDATA` 里的 Codex 桌面程序目录查找可执行文件，再查 `PATH`。其他系统查 `PATH`。同时安装了多个 Codex 时，可用 `CODEX_ROUTER_CODEX` 指定可执行文件。

## Windows PowerShell

```powershell
git clone https://github.com/kon-owr/codex-capability-router.git
Set-Location codex-capability-router
python --version
python install.py --with-hook
```

Windows Hook 默认使用 CMD 语法。如果 Codex 通过 PowerShell 执行 Hook，请运行 `python install.py --with-hook --windows-shell powershell`。以 Codex 实际执行 Hook 的 Shell 为准，安装终端可以不同。切换 Hook 命令后，请重新审查并信任。

## macOS、Linux 和 WSL

```sh
git clone https://github.com/kon-owr/codex-capability-router.git
cd codex-capability-router
python3 --version
python3 install.py --with-hook
```

在 WSL 发行版内使用它自己的 Python、Codex 和用户目录。Windows 桌面 Codex 会话按 Windows 步骤安装。

只安装手动 CLI 时，省略 `--with-hook`。安装器优先使用 `CODEX_HOME`，默认使用 `~/.codex`，Windows 则使用 `%USERPROFILE%\.codex`。可以通过 `--codex-home PATH` 选择其他目录；启动 Codex 时设置同一个 `CODEX_HOME`，以便它发现该目录中的 Hook。安装器将两个脚本写入 `scripts/`，缺少规则文件时写入 `capability-router/routes.json`，并按需合并 `hooks.json`。

## 手动安装

1. 将 `capability_router.py` 与 `capability_router_hook.py` 复制到所选 Codex 配置目录的 `scripts/` 子目录。
2. 如果尚无自定义规则，将 `routes/default.json` 复制为该目录下的 `capability-router/routes.json`。
3. 如需自动提示，向该目录 `hooks.json` 的 `hooks.UserPromptSubmit` 加入命令组，保留原有组。Python 与 Hook 脚本使用绝对路径，按系统要求加引号。以下为 POSIX 示例。

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "/usr/bin/python3 '/example/.codex/scripts/capability_router_hook.py'", "timeout": 5}]}
    ]
  }
}
```

Windows 使用 `commandWindows` 指定 Windows 命令，两个路径均加引号，按 JSON 语法转义反斜杠和引号。也可由安装器生成。参阅 [Codex Hooks](https://learn.chatgpt.com/docs/hooks)。

## 信任与验证

打开新的本地 Codex 会话。在 CLI 中使用 `/hooks` 查看并信任新定义。桌面会话使用同一配置目录时，可在其可用的 Hook 审查界面确认。

在克隆的仓库中运行：

```sh
python capability_router.py inventory . --refresh-plugin-inventory
python capability_router.py inventory .
python capability_router.py route . --task "生成 PDF 文件" --no-search --json
```

第一次查询成功且缓存开启时，第二次清单查询应返回 `hit`。验证真实 Hook 时，可以发送“为现有报告计划生成 PDF。不要创建文件，告诉我本轮收到的路由提示。”PDF 能力安装并可用时，Hook 应推荐 PDF。能力缺失时，CLI 仍可显示匹配的规则。

## 升级、卸载与恢复

- 用 `git pull` 更新仓库，再运行原来的安装命令。已有路由规则会保留。对照新版本 `routes/default.json` 按需合并新增规则。
- 卸载 Hook 时，从 `hooks.json` 移除对应命令。命令组为空时才移除该组。安装器把命令记录在 `capability-router/installed-hook.json`。完成后重新打开本地会话。
- 卸载 CLI 时，移除两个已安装的路由脚本。如果不再需要规则、缓存、验证记录或安装状态，可移除 `capability-router/` 下相应的路由器文件。保留 Codex 的其他配置。
- 需要回退时，先核对备份后是否有其他修改，再用带时间戳的 `*.capability-router-*.bak` 恢复被替换的文件。安装器会显示生成的备份路径。

## 故障排查

| 现象 | 检查项 |
| --- | --- |
| 没有 Hook 提示 | 确认本地 Codex 配置目录，在 `/hooks` 检查信任，并使用 `inventory` 中已有能力对应的任务测试。普通未匹配任务会保持静默。 |
| 清单查询不可用 | 检查 Codex 可执行文件和插件查询参数，必要时设置 `CODEX_ROUTER_CODEX`。 |
| 冷缓存时提示缺失 | 运行一次 `inventory --refresh-plugin-inventory`，Hook 给路由的时限为两秒。 |
| 安装器拒绝 Hook JSON | 修正现有 JSON 的语法或结构后重试。 |
| Python 版本过旧 | 用 Python 3.11 或更新版本运行安装器，Hook 会使用这个解释器的路径。 |
