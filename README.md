# Endercloud 的 Home Repo

这里是 Endercloud 的私人 Wiki 和跨项目工作入口。按 [AI Hero 的 Home Repo 模式](https://www.aihero.dev/ai-coding-dictionary/home-repo)，从这里启动 Agent，按任务打开一个或多个项目。直接在项目中启动 Agent 时，也能通过用户级入口调用同一份共享 Skills。

## 从哪里开始

| 任务 | 入口 |
|---|---|
| 修改 AllMatters 或 PixelGameDemo | [项目导航](AGENTS.md)列出本机路径和克隆地址。进入目标仓库后先读它的 `AGENTS.md` |
| 查找共享 Skill | 从本仓库根目录运行 `python tools/skills.py list`，按来源或调用方式筛选 |
| 打包源码或生成中文教程 | [工具说明](tools/README.md)提供 Repomix 和 PocketFlow 的按需调用命令、模型配置与依赖恢复步骤 |

跨项目共用的约定、术语、决策和工具在这里维护一份。只涉及某个项目的代码、文档、构建与测试命令留在该项目。接入新项目时，在 [AGENTS.md](AGENTS.md) 增加一行，写清项目名、用途、本地路径和克隆地址。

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

### 从另一个项目启动导读

在目标仓库的新会话中点名「用 `local/project-onboarding` 带我读取消攻击的输入路径」。共享入口指向 Home Repo 的解析器。新导读到阶段③ Scope Gate 暂停，等你选择范围。也可在 Home Repo 运行 `python tools/skills.py resolve local/project-onboarding` 核对入口。

`local` 只发现一级目录 `skills/*/SKILL.md`，按头部 `name`（缺省用目录名）点名调用。跨来源同名用完整 ID 区分，同一本地来源重名会报错。安装测试用 `python tools/skills.py install --home "临时 用户目录"` 指向隔离目录。

## 设计与图解

| 点名调用的 ID | 用途 | 触发方式 |
|---|---|---|
| `garden-skills/web-design-engineer` | 新建网页、仪表盘、视觉原型 | 可自动选择 |
| `impeccable/impeccable` | 界面评审、交互与可访问性改进 | 可自动选择 |
| `garden-skills/figure-studio` | 生成架构图、时序图、可编辑图件 | 点名 |
| `visual-explainer/visual-explainer` | 用 HTML 解释代码变更、项目结构 | 点名 |

四个入口独立使用。Figure Studio 的 `scripts/fig.mjs` 需要 Node.js 18+。Windows 下从目标项目运行解析目录中的 `scripts/impeccable.cmd`，首次调用可能下载并校验引擎。更新 Impeccable 时只取 `.agents/skills/impeccable` 和根目录的许可证及 NOTICE.md。Visual Explainer 取 `plugins/visual-explainer`，未启用 MCP。

## 维护共享入口

- [sources.json](sources.json) 记录来源、固定提交、许可证和条目数，[upstream/](upstream/) 保存对应文件。更新时检查目录、相对引用和许可证，再用 `list` 和 `resolve` 核对条目。
- 修改 [共享入口模板](tools/gateway.md) 或移动本仓库后，重新运行 `python tools/skills.py install`。仅更新 Skill 内容时，已有入口会直接读取本仓库的文件。
- 新增独立工具、MCP 或插件时，在 [工具登记表](tools/README.md) 记录来源、安装方式与运行环境。
