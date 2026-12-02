# Endercloud 的 Home Repo

这是私人 Wiki 和共享 Skills 仓库。从这里启动 Agent 可按 [AGENTS.md](AGENTS.md) 导航到 AllMatters。从项目直接启动时，通过各 harness 的用户级 Skills 入口调用。

## 连接本机 harness

在 Windows 上，从此仓库运行：

```powershell
python tools/skills.py install
```

安装创建一个 `personal-wiki-skills` 入口。Codex 与 DeepSeek Harness 使用 `~/.agents/skills`，Claude Code 使用 `~/.claude/skills`，Antigravity CLI 使用 `~/.gemini/config/skills`。四端均解析同一个 Git checkout。移动 checkout 后重新执行安装命令即可更新绝对路径。若 Orca 为某个账户配置了独立用户目录，先核对其配置再指定 `--home`，或按该 harness 的实际用户配置部署入口。

## 使用 Skills

例如「用 Home Repo 的 p-stack `tdd`」或「用 Home Repo 的 Matt Pocock `tdd`」。需要自动挑选的场景包括模块设计、排障和完成前验证。指定来源时可查看解析出的文件及上游提交：

```powershell
python tools/skills.py resolve pstack/tdd
python tools/skills.py list --source mattpocock
python tools/skills.py list --mode auto
```

`workflow` 要点名调用，`requires-runtime` 是需要专用环境的 p-stack Benny 自动化。其他条目可按来源点名。涉及特定插件、账户、子 Agent 或命令的步骤依赖当前 harness 的环境。例如 Matt Pocock 的工单相关流程需要项目的工单配置，p-stack 的 `bro` 还引用独立的上游项目。

## 版本与登记

`upstream/` 保存固定提交的文件，`sources.json` 记录版本。更新时对照上游提交检查完整目录、相对引用和许可证，再重跑本机调用检查。 [工具登记](tools/README.md)记录未来接入的 MCP、插件和小项目。
