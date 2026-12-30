---
name: project-onboarding
description: 点名 local/project-onboarding，带着二次开发问题读陌生项目，生成 Quick 入口说明、可离线自学的 Standard 源码导读，或从已有章节和卡点续讲。单次查符号无需启动全套流程。
---

# 从最小用例读到独立推演

从 Home Repo 运行 `python tools/skills.py resolve local/project-onboarding` 定位本入口。
新项目从①开始。用户带着已有章节提问时，直接进入下面的导师带读。

Standard 的自学材料覆盖 L1 用途与用户、L2 最小输入和结果、L3 模块职责、L4 一次操作中的状态变化。
L5 要能分辨设计记录和推断，L6 要能独立追踪陌生路径，推演新需求的修改点、影响与验证办法。无需改项目代码。

## 八阶段

① **确定目标。** 记录具体问题、源码位置、分支、提交和工作区改动。先读目标项目指令。无 Git 时记录快照，有改动时另记快照。个人材料只写 Home Repo 的 `workspace/onboarding/<project>/`。

② **侦察。** 区分自有代码、依赖和生成物。沿最小用例寻找入口、可见输出及测试。优先本地模拟，涉及付费、凭据或真实写入就停在边界。无法运行时列出静态结论、阻塞点和补验命令。

③ **画顶层地图。** 用[领域清单](references/domain-modeling.md)区分核心对象，再用[模块清单](references/codebase-design.md)标出入口、职责和外部边界。此时画到能选择范围即可。

### Scope Gate · 暂停并等待选择

给用户一页能在一分钟读完的项目体检单。写明目标与版本、运行结果与阻塞点、顶层子系统、拟追踪的 3–5 条路径、推荐范围及暂跳内容。列出三个选项，等用户明确选择后再继续。

- **全量继续**，按体检单进入④。
- **聚焦单个子系统**，重排候选路径，只保留该系统及必要的跨模块关系。
- **降为 Quick**，跳过④⑤，复用最小用例与简图，按下方 Quick 约定交付 L1–L3 的 README。

④ **追踪行为。** 按[行为清单](references/behavior-tracing.md)追踪 3–5 条代表路径。区分注册、触发和接收，标出状态写入、失败分支、断点和可观察结果。

⑤ **核对历史。** 按[设计历史清单](references/design-history.md)回查提交和决策记录。逐节点标证据，缺少动机记录就保留未知。

⑥ **编排章节。** 从实际体验进入概念和地图，再讲启动、行为、状态、异常、取舍和独立探索。每章用问题开场，给出图解、应读符号、可跳内容、验证方法和自测。留一条没讲过的路径给读者。

章标题直接问一个能用源码判定的问题。首段给具体输入，请读者先预测两个可观察结果，再沿调用图核对源码，最后把结论和依据放入 `answer`。图前给定位任务，例如「在哪里第一次需要查分类？」图后请读者指出支持判断的箭头、符号或条件。把图放在问题之后，别让未引用的图跑到题目前面。

⑦ **写材料。** 正文只写 Markdown。按下方约定生成图和索引。记录实际使用的工具，把运行范围和未验证项写在首章。

⑧ **验收。** 运行两个脚本，回读原文件核对箭头、调用顺序和证据。定位失败回④，打包失败回⑦。单独离线打开 HTML，检查章节和进度、架构跳转、源码和答案折叠、术语跳转。报告实际执行结果与未验证项。

## Quick 输入和命令

选择 Quick 后，按 [Quick 模板](templates/quick-readme.md) 写 `README.md`，替换示例路径。在固定的 `## 入口` 小节，每行用一个列表项和一对反引号列出一个源码相对路径。只交付 README，无需索引和离线页。

从 Home Repo 运行 `python skills/project-onboarding/scripts/validate_map.py $bundle --repo $repo --quick`，将 `$bundle` 指向材料目录，`$repo` 指向源码根目录。脚本只检查泄密、敏感路径与入口，运行结果和职责仍须回读核对。

## Standard 输入和命令

从 Home Repo 根目录运行，替换材料目录与源码根目录。Python 3.10+，无第三方 Python 包。填写 commit_sha 时额外用本机 Git 比对 HEAD 前缀。快照标识及未提交内容由导师回读核对。

```powershell
$bundle = "workspace/onboarding/demo"
$repo = "E:/Projects/demo"
python skills/project-onboarding/scripts/validate_map.py $bundle --repo $repo
python skills/project-onboarding/scripts/build_site.py $bundle --repo $repo
```

- `data/project-map.json` 遵循[索引结构](templates/project-map.schema.json)。用 `facts.commit_sha` 或 `facts.snapshot` 标版本。模块 paths 用相对路径，目录以 / 结尾。节点的 symbol 用 Python 函数或类的短名，重名用定义内的 anchor 片段区分。`.gd` 支持 class_name、缩进内部类和普通或静态 func，`.cs` 支持类、结构体、接口和常见单行方法声明（含表达式体）。可用 `类型.方法` 或声明同行的 `anchor` 消歧。复杂语法或范围不明时回读定义，不能用调用行代替。其他语言精确匹配单词，anchor 必须同一行。行号只看校验输出。
- `guide/01-start.md` 等按文件名排序。文件名主干即 chapter，用英文字母、数字、短横线和下划线，避免连续两个短横线。用 `## 节点 {#node}` 定义术语，用 `[节点](02-flow.md#node)` 或 `[流程](02-flow.md)` 跳转。
- [正文渲染器](scripts/guide.py)支持一至六级 `#` 标题、单行段落、单层有序或无序列表、双星号粗体、行内代码和三反引号代码块。支持连续一级 `>` 引用和单行表头表格，分隔行每列用至少三个短横线。单元格内的竖线写成 `\|` 或放入行内代码。原生 HTML 只显示为文本。链接仅指向本地章节或术语。
- 三反引号后写 `answer` 折叠并换行显示答案。源码逐字摘录写 `python source=src/main.py`，路径相对源码根目录，含空格用双引号。校验器去除两边全部空白后精确匹配连续子串，仍需人工核对缩进和字符串中的空格。删改、拼接或伪代码写 `python example`，页面标「示意片段」，跳过逐字匹配。旧版无标记代码块显示未逐字核对。
- 直接输出 `diagrams/architecture.svg`，每个模块恰好一个 `<g id="模块ID">`，构建时按索引生成链接。其他图也用静态 SVG。原图正文字号建议 ≥ 14px，窄屏可切到原尺寸横向平移。用 viewBox、基础形状、文本及直接的 fill、stroke 属性，省去 style、脚本、外链、defs 和 marker。完整白名单见渲染器的 SVG_TAGS 和 SVG_ATTRS。
- 每张图最多引用一次，单独一行写 `![模块](../diagrams/architecture.svg)`，未引用的图置于章前。guide、diagrams、data 只放章节 Markdown、静态 SVG 和 project-map.json。可选的 Mermaid 图源放在同级 `sources/`，构建器不会转换 `.mmd`。
- 在 `facts.verification_scope` 写明「真实运行」「离线模拟」或混合范围，静态分析可省略。只给走过的分支标 `runtime-verified`。[首页](templates/reader.html)按路径引用计数，同一符号在不同路径分别取证。未运行的分支在对应章节设标题锚点，如 `## 自动重试 {#retry}`，在 `facts.flows[]` 填 `"label": "自动重试", "anchor": "retry"`，缺省显示路径 ID 并跳到章首。命中密钥或敏感路径时先移除泄露内容，再构建。

## 版本变化时

先运行 `python skills/project-onboarding/scripts/diff_map.py $bundle --repo $repo`。默认比较索引提交与 HEAD，可追加 `--to <rev> --json`。按模块、章节、直接命中的节点和仅模块关联的路径回读源码，补查新增文件。可用 `facts.test_targets` 把已有自测 ID 映射到 `{"chapters":["01-start"],"flows":["run"]}`，至少填一组。未映射的题目由导师确认归属。

清单只读。旧快照的未提交内容无法从提交差异恢复，另核对当前工作区。基线不可达时重新确认版本。复查章节、摘录、证据和自测后由导师统一更新索引，再校验和构建。版本不符时先解释差异，不能沿用旧成绩。

## 模式 C · 自学与按问题带读

先交付自由翻阅的材料。翻页和展开答案只改变页面阅读位置，不能证明已通过 L5/L6。
用户提问时核对版本、learning.chapter、levels、self_tests 与 blockers，回读源码，从卡点续讲。
例如先解释一个事件，再请读者独立找另一事件，预测取消订阅后哪个状态不再更新。只问注册点时答完即可。
给 AI 学员发题只发题干和必要输入，先收预测，再开放相应图和源码，作答后才给答案。别把含答案的整份 Markdown 或 HTML 当作题干。提前看过答案就按开卷复述记录，在带读记录标明题目和已见内容，不作独立通过依据。模拟课在 `facts.goal` 标明「AI 学员模拟」。L6 另用陌生路径独立复测。

把实际续读章节、自测结果和卡点回写 `learning` 并重建。卡点写清题目和下一步，首页会显示卡点与 `review` 自测。已阅读记 `read`，未作答保留 `pending`。

- L1–L3 在带读中已自然展示的能力，按实际回答逐项确认后记 `passed`。读者明确跳过的基础项记 `skipped`。不可根据高阶成绩倒推基础项。L5 须由读者区分设计证据与推断。
- **L6 独立复测。** 导师一旦给出关键接口签名、修改点或具体测试用例，本题与 L6 总评只能记 `review`。在 `blockers` 写入 `needs-unassisted-retest` 和待复核能力，禁止记 `passed` 或清空该卡点。读者答对提示题、导师代跑验证都不能解除限制。
- 换一条教材和带读均未讲过的路径，只给需求。读者须独立定位修改点、说明影响范围、提出可证伪的验证方法（输入、预期及推翻方案的观察结果）。三项齐全才将新题和 L6 记 `passed`，移除对应复测卡点，保留原提示题的 `review` 记录。

## 可选工具

默认关闭外部增强，每次最多三类。外部 Skill 使用前运行 `python tools/skills.py resolve <source>/<name>` 核对路径、版本和触发方式。条件不满足、解析失败或环境缺失时直接降级。

- 大仓库切片可按[工具登记](../../tools/README.md)用 Repomix，关键结论回读原件。降级用文件清单、原生检索与 Git。
- 用户点名可用 `garden-skills/figure-studio`，导出后仍需核对白名单。未使用或不可用时直接编写上述 SVG，可用 Mermaid 辅助梳理关系。
- 仅明确要求定制时选 `garden-skills/web-design-engineer` 或用户点名的 `visual-explainer/visual-explainer` 之一。降级用内置模板。
- PocketFlow Tutorial 仅作分析样本。深挖历史或影响范围时，可提示用户手动调用 pstack 的 `/why`、`/blast-radius`，主流程不自动触发。
