# 工具登记

每个 MCP、插件或独立工具用一行登记。安装在实际运行工具的 harness 中完成。

| 名称 | 类型 | 来源 URL | 安装方式 | 适用 harness |
|---|---|---|---|---|
| Repomix | CLI | [yamadashy/repomix](https://github.com/yamadashy/repomix) | npm 本地安装 1.19.0，依赖见 package-lock.json | 可运行 Node.js 22+ 的终端 |
| PocketFlow Tutorial | CLI | [The-Pocket 固定提交 05b24cb](https://github.com/The-Pocket/PocketFlow-Tutorial-Codebase-Knowledge/tree/05b24cbbb0fe409c5e23c9791f0342f07524ffdc) | tools/pocketflow 独立 Python 3.12 环境 | 可运行 Python 的终端 |

## 从 Home Repo 按需调用

在仓库根目录运行。路径相对于当前工作目录，两个工具都可用 `--help` 查看完整参数。

```powershell
python tools/run.py repomix "E:\Projects\My App" --compress -o repomix-output.xml
python tools/run.py pocketflow --dir "E:\Projects\My App" --language Chinese
```

Repomix 生成的 XML 可能包含源码。PocketFlow 会把选中的源码发到配置的模型接口，默认将教程写入 `tools/output/<项目名>/index.md` 和同目录的章节文件。可用 `-o` 指定输出目录。

### 配置 PocketFlow

在 `tools/pocketflow/.env` 或当前终端环境设置 `GEMINI_API_KEY` 和 `GEMINI_MODEL`，模型名填写账户可用的版本。也可使用兼容 OpenAI 的接口，例如本机 Ollama 已有模型时用以下配置，替换模型名即可。上游会自动追加 `/v1/chat/completions`。

```dotenv
LLM_PROVIDER=OLLAMA
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=本机模型名
```

本地保留了上游入口、流程、节点、utils、依赖清单、环境变量样例和 MIT 许可证。对 `utils/call_llm.py` 的改动将提示词日志与响应缓存固定在 `tools/pocketflow/.runtime/`。该目录、.env 和默认产物均已被 Git 忽略。`--no-cache` 仍会写日志。

### 新机器恢复依赖

```powershell
npm.cmd ci --prefix tools/repomix
uv venv --python 3.12 tools/pocketflow/.venv
uv pip sync --python tools/pocketflow/.venv/Scripts/python.exe tools/pocketflow/requirements.lock
python tools/run.py repomix --version
python tools/run.py pocketflow --help
```
