"""CLI smoke tests. The sample project is never imported or executed."""

import hashlib
import json
import os
import re
import math
from contextlib import redirect_stderr, redirect_stdout
from html import unescape
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/project-onboarding/scripts"
sys.path.insert(0, str(SCRIPTS))
import build_site
from validate_map import cli, SCHEMA, check_shape, locate
sys.path.pop(0)


def sample(root):
    for folder in ["guide", "diagrams", "data", "src"]:
        (root / folder).mkdir()
    files = {
        "src/main.py": "def main():\n    return create_tutorial_flow()\n",
        "src/flow.py": "# Demo\ndef create_tutorial_flow():\n    return 'ready'\n",
        "guide/01-start.md": """# 入口
[读流程](02-flow.md) · [节点](02-flow.md#node)
![模块](../diagrams/architecture.svg)
```python
def main():
    return create_tutorial_flow()
```
""",
        "guide/02-flow.md": """# 流程
## 节点 {#node}
先预测哪个节点最早运行。
```answer
从入口沿流程查找起点。
```
[返回](01-start.md)
""",
        "diagrams/architecture.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 60">
<g id="cli"><rect x="5" y="5" width="110" height="50" fill="#e3f2eb"/>
<text x="36" y="35">入口</text></g>
<path d="M115 30H180" stroke="black"/>
<a data-module="flow" href="#02-flow"><rect x="180" y="5" width="110" height="50" fill="#fff0cf"/>
<text x="210" y="35">流程</text></a></svg>""",
    }
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    project = {
        "facts": {
            "snapshot": "demo-1", "tier": "Standard", "goal": "谁组装流程？",
            "modules": [
                {"id": "cli", "chapter": "01-start", "paths": ["main.py"]},
                {"id": "flow", "chapter": "02-flow", "paths": ["flow.py"]},
            ],
            "flows": [{"id": "run", "chapter": "02-flow", "nodes": [
                {"module": "cli", "relative_path": "main.py", "symbol": "main",
                 "evidence": "source-confirmed"},
                {"module": "flow", "relative_path": "flow.py", "symbol": "create_tutorial_flow",
                 "evidence": "source-confirmed"},
            ]}],
            "unknowns": [],
        },
        "learning": {
            "chapter": "01-start", "levels": {f"L{i}": "pending" for i in range(1, 7)},
            "self_tests": {}, "blockers": [],
        },
    }
    (root / "data/project-map.json").write_text(json.dumps(project), encoding="utf-8")
    return project


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class TestOnboarding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = sample(self.root)
        self.facts = self.project["facts"]
        self.node = self.facts["flows"][0]["nodes"][1]
        self.index = self.root / "index.html"
        self.map = self.root / "data/project-map.json"
        self.svg = self.root / "diagrams/architecture.svg"

    def run_cli(self, script="validate_map", error=None, repo=None, options=()):
        previous = self.index.read_bytes() if self.index.exists() else None
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", SCRIPTS / f"{script}.py", self.root,
             "--repo", repo or self.root / "src", *options], capture_output=True, encoding="utf-8")
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(previous, self.index.read_bytes() if self.index.exists() else None)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def save(self):
        self.map.write_text(json.dumps(self.project), encoding="utf-8")

    def test_offline_reader(self):
        before = self.map.read_bytes()
        self.assertIn("flow.py:2 create_tutorial_flow", self.run_cli())
        self.assertIn("static-only", self.run_cli("build_site"))
        self.assertEqual(self.map.read_bytes(), before)
        html = self.index.read_text(encoding="utf-8")
        self.assertNotRegex(html, r"(?i)fetch\s*\(|https?://|\.md[\"#]|<link\b")
        for marker in ("static-only", "仅核对源码 · 0/2 经运行验证", "updatePosition", "aria-current",
                       "查看源码", "核对答案", "L6 待学", "return create_tutorial_flow()"):
            self.assertIn(marker, html)
        tags = Document(html).tags
        ids = [a["id"] for _, a in tags if "id" in a]
        self.assertEqual(len(ids), len(set(ids)))
        links = [a["href"] for tag, a in tags if tag == "a"]
        self.assertIn("#02-flow--node", links)
        self.assertTrue(all(link.startswith("#") and link[1:] in ids for link in links))
        self.assertEqual({a["data-module"]: a["href"] for _, a in tags if "data-module" in a},
                         {"cli": "#01-start", "flow": "#02-flow"})
        header, body = html.split("</header>")
        self.assertEqual([a["class"] for tag, a in Document(header).tags if tag == "details"],
                         ["evidence", "learning"])
        self.assertEqual([a["class"] for tag, a in Document(body).tags if tag == "details"],
                         ["code unverified", "answer"])
        self.assertTrue(all("open" not in a for tag, a in tags if tag == "details"))

    def test_missing_and_duplicate_symbol_then_anchor(self):
        path = self.root / "src/flow.py"
        path.write_text("# create_tutorial_flow\n", encoding="utf-8")
        self.run_cli(error="create_tutorial_flow: 0 matches")
        path.write_text("class A:\n def create_tutorial_flow(self): return 1\n"
                        "class B:\n def create_tutorial_flow(self): return 2\n", encoding="utf-8")
        self.run_cli(error="2 matches")
        self.node["anchor"] = "return 2"
        self.save()
        self.assertIn("flow.py:4", self.run_cli())

    def test_resume_and_unassisted_retest(self):
        learning = self.project["learning"]
        learning.update(chapter="02-flow", blockers=["needs-unassisted-retest <查调用方>"],
                        self_tests={"设计 & 验证": "review", "other": "passed"})
        learning["levels"].update(L1="skipped", L6="passed")
        self.save()
        self.run_cli(error="needs-unassisted-retest")
        learning["levels"]["L6"] = "review"
        self.save()
        self.run_cli("build_site")
        header = self.index.read_text(encoding="utf-8").split("<header>")[1].split("</header>")[0]
        self.assertIn('href="#02-flow"', header)
        self.assertIn("L1 跳过", header)
        self.assertIn("needs-unassisted-retest &lt;查调用方&gt;", header)
        self.assertIn("设计 &amp; 验证", header)
        self.assertNotIn("other", header)
        learning["blockers"] = ["独立设计新用例"]
        self.save()
        self.run_cli("build_site")
        self.assertIn("独立设计新用例", self.index.read_text(encoding="utf-8"))

    def test_verification_by_path_reference(self):
        self.facts["verification_scope"] = "离线模拟"
        self.facts["flows"].append({"id": "retry", "chapter": "02-flow", "anchor": "node", "label": "自动重试",
                                    "nodes": [dict(self.node)]})
        for node in self.facts["flows"][0]["nodes"]:
            node["evidence"] = "runtime-verified"
        self.save()
        self.run_cli("build_site")
        header = self.index.read_text(encoding="utf-8").split("<header>")[1].split("</header>")[0]
        self.assertIn("离线模拟覆盖 2/3 条路径引用", header)
        self.assertIn('href="#02-flow--node"', header)
        self.assertIn("自动重试 · 1 处仅核对源码", header)
        self.facts["flows"][1]["anchor"] = "missing"
        self.save()
        self.run_cli(error="missing anchor #02-flow--missing")

    def test_excerpt_and_illustration(self):
        page = self.root / "guide/extra.md"
        page.write_text("```python source=main.py\nreturn   create_tutorial_flow( )\n```\n"
                        "```python example\nreturn simplified()\n```", encoding="utf-8")
        self.run_cli("build_site")
        html = self.index.read_text(encoding="utf-8")
        for marker in ("逐字摘录", "main.py", "示意片段", "simplified()", 'class="answer"'):
            self.assertIn(marker, html)
        for info, code, error in [
            ("source=main.py", "return changed()", "extra.md:1"),
            ("source=main.py", "  ", "empty excerpt"),
            ("source=../index.html", "test", "repository-relative"),
            ("source=", "test", "fence"),
            ("source=main.py example", "test", "fence"),
        ]:
            with self.subTest(info=info, code=code):
                page.write_text(f"```python {info}\n{code}\n```", encoding="utf-8")
                self.run_cli("build_site", error=error)

    def test_atomic_replace_retries_only_sharing_errors(self):
        self.index.write_text("old", encoding="utf-8")
        locked = OSError("locked")
        locked.winerror = 32
        for exc, count in [(locked, 4), (PermissionError(), 4), (OSError("disk full"), 1)]:
            with self.subTest(exc=exc), patch.object(Path, "replace", side_effect=exc) as replace, \
                    patch("time.sleep") as sleep:
                with self.assertRaisesRegex(OSError, "页面仍为旧版" if count == 4 else "disk full"):
                    build_site.replace_page(self.root / "temporary", self.index)
                self.assertEqual(replace.call_count, count)
                self.assertEqual(sleep.call_count, count - 1)
                self.assertEqual(self.index.read_text(), "old")
        with patch.object(Path, "replace", side_effect=[locked, None]) as replace, \
                patch("time.sleep") as sleep:
            build_site.replace_page(self.root / "temporary", self.index)
            self.assertEqual(replace.call_count, 2)
            sleep.assert_called_once_with(0.05)

    def test_failed_replace_keeps_old_page_and_cleans_temporary(self):
        self.index.write_text("old", encoding="utf-8")
        before = set(self.root.iterdir())
        with patch.object(Path, "replace", side_effect=PermissionError()), \
                patch.object(sys, "argv", ["build", str(self.root), "--repo", str(self.root / "src")]), \
                redirect_stderr(StringIO()) as errors, redirect_stdout(StringIO()):
            with self.assertRaises(SystemExit) as failure:
                cli(build_site.build)
            self.assertEqual(failure.exception.code, 1)
            self.assertIn("页面仍为旧版", errors.getvalue())
            self.assertEqual(self.index.read_text(), "old")
            self.assertEqual(set(self.root.iterdir()), before)

    def test_cleanup_lock_preserves_build_error(self):
        self.index.write_text("old", encoding="utf-8")
        with patch.object(Path, "replace", side_effect=OSError("disk full")), \
                patch.object(Path, "unlink", side_effect=PermissionError("locked")) as unlink, \
                patch("time.sleep"), redirect_stderr(StringIO()) as errors, redirect_stdout(StringIO()):
            with self.assertRaisesRegex(OSError, "disk full"):
                build_site.build(self.root, self.root / "src")
            self.assertEqual(unlink.call_count, 4)
            self.assertIn("locked", errors.getvalue())
            self.assertEqual(self.index.read_text(), "old")

    def missing(self, reason):
        if os.getenv("ONBOARDING_STRICT_TESTS") == "1":
            self.fail("[FAIL:STRICT_SKIP_BLOCKED] " + reason)
        self.skipTest(reason)

    def browser(self):
        override = os.getenv("CHROME_BIN")
        if override:
            if not Path(override).is_file() or not os.access(override, os.X_OK):
                self.fail("[FAIL:BROWSER_ENV_INVALID] CHROME_BIN")
            return override
        for name in ("msedge", "chromium", "chromium-browser", "google-chrome"):
            if path := shutil.which(name):
                return path
        for path in (
            "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
            "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
            "C:/Program Files/Google/Chrome/Application/chrome.exe",
            "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ):
            if Path(path).is_file():
                return path
        self.missing("set CHROME_BIN to a local Chromium browser")

    def launch(self, probe):
        try:
            timeout = float(os.getenv("ONBOARDING_BROWSER_TIMEOUT", "45"))
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError
        except ValueError:
            self.fail("[FAIL:CONFIG_INVALID] ONBOARDING_BROWSER_TIMEOUT")
        args = [self.browser(), "--headless", "--dump-dom", "--no-first-run",
                "--disable-background-networking", "--disable-sync", "--allow-file-access-from-files", "--virtual-time-budget=3000",
                "--host-resolver-rules=MAP * ~NOTFOUND", f"--user-data-dir={self.root / 'profile'}"]
        if sys.platform == "linux" and os.getenv("ONBOARDING_CHROME_NO_SANDBOX") == "1":
            print("WARNING: --no-sandbox for isolated Linux containers only", file=sys.stderr)
            args.append("--no-sandbox")
        try:
            result = subprocess.run([*args, probe.as_uri()], capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            self.fail("[FAIL:BROWSER_TIMEOUT]")
        except OSError as exc:
            self.fail(f"[FAIL:BROWSER_LAUNCH_FAILED] {exc}")
        if result.returncode:
            self.fail(f"[FAIL:BROWSER_LAUNCH_FAILED] {result.stderr[-500:]}")
        match = re.search(rb'<pre id="__probe_result__">([^<]+)</pre>', result.stdout)
        if not match:
            self.fail("[FAIL:BROWSER_PROBE_INCOMPLETE]")
        return json.loads(unescape(match[1].decode("utf-8")))

    def probe(self, checks):
        html = self.index.read_text(encoding="utf-8")
        hook = """<script>
window.errors = [];
for (const type of ['error','unhandledrejection','securitypolicyviolation'])
  addEventListener(type,e=>errors.push(type+': '+(e.message||e.reason||e.violatedDirective)));
</script>"""
        (self.root / "instrumented.html").write_text(html.replace("<head>", "<head>" + hook, 1),
                                                       encoding="utf-8")
        frames = "".join(f'<iframe width="{w}" height="{h}" src="instrumented.html"></iframe>'
                         for w, h in [(390, 844), (1024, 768), (1440, 900)])
        probe = self.root / "probe.html"
        probe.write_text('<meta charset="utf-8">' + frames + """
<pre id="__probe_result__"></pre>
<script>
onload = async () => {
  const results = [];
  for (const frame of document.querySelectorAll("iframe")) {
    const doc = frame.contentDocument, win = frame.contentWindow;
    const one = s => doc.querySelector(s), all = s => [...doc.querySelectorAll(s)];
    const style = e => win.getComputedStyle(e);
    const check = (ok, why) => { if (!ok) throw Error(why); };
    const tick = () => new Promise(resolve=>setTimeout(resolve, 30));
    try {
      check(win.innerWidth == frame.width && win.innerHeight == frame.height, 'viewport');
      """ + checks + """
      await tick();
      check(!win.performance.getEntriesByType('resource').length, 'resource request');
    } catch(e) { win.errors.push(String(e)); }
    results.push([win.innerWidth, win.errors]);
  }
  document.getElementById('__probe_result__').textContent = JSON.stringify(results);
};
</script>""", encoding="utf-8")
        self.assertEqual(self.launch(probe), [[390, []], [1024, []], [1440, []]])

    def test_gate_errors(self):
        with patch.dict(os.environ, CHROME_BIN=str(self.root / "absent")):
            with self.assertRaisesRegex(AssertionError, "BROWSER_ENV_INVALID"):
                self.browser()
        with patch.dict(os.environ, ONBOARDING_STRICT_TESTS="1"):
            with self.assertRaisesRegex(AssertionError, "STRICT_SKIP_BLOCKED"):
                self.missing("dependency")
            with patch("shutil.which", return_value=None), patch.object(Path, "is_file", return_value=False), \
                    patch.dict(os.environ, CHROME_BIN=""):
                for dependency in (self.git, self.browser):
                    with self.assertRaisesRegex(AssertionError, "STRICT_SKIP_BLOCKED"):
                        dependency()
        with patch.dict(os.environ, ONBOARDING_BROWSER_TIMEOUT="0"):
            with self.assertRaisesRegex(AssertionError, "CONFIG_INVALID"):
                self.launch(self.index)
        with patch.object(self, "browser", return_value="chrome"), patch("subprocess.run") as run, \
                patch.dict(os.environ, ONBOARDING_CHROME_NO_SANDBOX="0", ONBOARDING_BROWSER_TIMEOUT="45"):
            run.side_effect = subprocess.TimeoutExpired("chrome", 45)
            with self.assertRaisesRegex(AssertionError, "BROWSER_TIMEOUT"):
                self.launch(self.index)
            self.assertNotIn("--no-sandbox", run.call_args.args[0])
            run.side_effect = None
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"failed")
            with self.assertRaisesRegex(AssertionError, "BROWSER_LAUNCH_FAILED"):
                self.launch(self.index)
            run.return_value.returncode = 0
            with patch.object(sys, "platform", "linux"), redirect_stderr(StringIO()) as err, \
                    patch.dict(os.environ, ONBOARDING_CHROME_NO_SANDBOX="1"):
                with self.assertRaisesRegex(AssertionError, "BROWSER_PROBE_INCOMPLETE"):
                    self.launch(self.index)
                self.assertIn("--no-sandbox", run.call_args.args[0])
                self.assertIn("--no-sandbox", err.getvalue())

    def test_teaching_guards(self):
        skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
        gate = skill[skill.index("③ **"):skill.index("④ **")]
        for phrase in ("Scope Gate", "暂停并等待选择", "等用户明确选择", "全量继续", "聚焦单个子系统", "降为 Quick"):
            self.assertIn(phrase, gate)
        self.assertNotRegex(skill, r"自动跳过|默认.{0,8}④|无需等待")
        for phrase in ("L6 独立复测", "needs-unassisted-retest", "翻页和展开答案", "不能证明已通过", "可证伪",
                       "先预测", "图前", "图后", "只发题干", "开卷复述", "陌生路径独立复测"):
            self.assertIn(phrase, skill)
        for level in ("L4", "L5", "L6"):
            with self.assertRaisesRegex(ValueError, level):
                self.project["learning"]["levels"][level] = "skipped"
                check_shape(self.project, SCHEMA)
            self.project["learning"]["levels"][level] = "pending"
        self.project["learning"]["blockers"] = ["needs-unassisted-retest"]
        for state in ("passed", "pending", "read", "failed", "review"):
            self.project["learning"]["levels"]["L6"] = state
            self.save()
            self.run_cli(error=None if state == "review" else "needs-unassisted-retest")
        template = (SCRIPTS.parent / "templates/reader.html").read_text(encoding="utf-8")
        self.assertIn("""content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'" """.strip(), template)
        self.assertNotRegex(template, r"fetch\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|indexedDB|showSaveFilePicker|createWritable")

    def test_open_answers_fit_in_browser(self):
        page = self.root / "guide/02-flow.md"
        with page.open("a", encoding="utf-8") as f:
            f.write("\n```answer\n" + "X" * 300 + "\n```\n")
        self.run_cli("build_site")
        self.probe("""
        all('details').forEach(d=>d.open=true);
        const answers = all('.answer pre');
        check(answers.length===2 && answers.every(p=>p.clientWidth && p.scrollWidth<=p.clientWidth), 'answers');
        check(style(one('pre')).whiteSpace==='pre', 'source');
        """)

    def test_learning_snapshot_and_escaped_content(self):
        self.facts["goal"] = "<script>alert(0)</script> {{body}}"
        self.node["evidence"] = "runtime-verified"
        self.project["learning"]["levels"]["L5"] = "read"
        self.save()
        self.run_cli("build_site")
        html = self.index.read_text(encoding="utf-8")
        self.assertIn("demo-1", html)
        self.assertIn("partial", html)
        self.assertIn("运行方式未注明", html)
        self.assertIn("L5 已读", html)
        self.assertIn("&lt;script&gt;alert(0)&lt;/script&gt; {{body}}", html)
        self.assertEqual(html.count("<script>"), 1)
        self.facts["flows"][0]["nodes"][0]["evidence"] = "runtime-verified"
        self.facts["verification_scope"] = "真实运行"
        self.save()
        self.assertIn("runtime-verified", self.run_cli("build_site"))
        self.assertIn("真实运行覆盖 2/2 条路径引用", self.index.read_text(encoding="utf-8"))

    def git(self, *args):
        if not shutil.which("git"):
            self.missing("git")
        return subprocess.check_output([
            "git", "-C", self.root / "src", "-c", "user.name=Test", "-c", "user.email=test@example.com",
            "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.quotepath=false",
            "-c", "core.hooksPath=unused-hooks", *args], encoding="utf-8").strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def test_commit_checked_against_checkout(self):
        repo = self.root / "src"
        self.git("init", "-q")
        head = self.commit()
        self.facts["commit_sha"] = head[:12]
        self.facts.pop("snapshot")
        self.save()
        self.assertIn("create_tutorial_flow", self.run_cli(repo=repo))
        with (repo / "main.py").open("a", encoding="utf-8") as source:
            source.write("\n# local change\n")
        self.run_cli(error="snapshot", repo=repo)
        self.facts["snapshot"] = "local-edit"
        self.save()
        self.assertIn("create_tutorial_flow", self.run_cli(repo=repo))
        self.facts["commit_sha"] = "0" * 40
        self.save()
        self.run_cli("build_site", error="does not match Git HEAD", repo=repo)

    def test_invalid_rebuild_preserves_previous_output(self):
        self.run_cli("build_site")
        self.map.write_text('{"facts":', encoding="utf-8")
        self.run_cli("build_site", error="project-map.json")

    def test_module_ownership(self):
        self.node["module"] = "cli"
        self.save()
        self.run_cli(error="not covered by module cli")
        folder = self.root / "src/lib"
        folder.mkdir()
        (self.root / "src/flow.py").rename(folder / "flow.py")
        self.node.update(module="flow", relative_path="lib/flow.py")
        self.facts["modules"][1]["paths"] = ["lib/"]
        self.save()
        self.run_cli()

    def test_bold_link(self):
        page = self.root / "guide/01-start.md"
        page.write_text("**[Flow](02-flow.md#missing)**", encoding="utf-8")
        self.run_cli(error="missing anchor")
        page.write_text("**[Flow](02-flow.md#node)**", encoding="utf-8")
        self.run_cli("build_site")
        self.assertIn('<strong><a href="#02-flow--node">Flow</a></strong>',
                      self.index.read_text(encoding="utf-8"))

    def test_exact_non_python_symbol(self):
        (self.root / "src/flow.ts").write_text("const runMore = 0;\nfunction run() {}", encoding="utf-8")
        self.node.update(relative_path="flow.ts", symbol="run")
        self.facts["modules"][1]["paths"] = ["flow.ts"]
        self.save()
        self.assertIn("flow.ts:2 run", self.run_cli())

    def test_broken_svg(self):
        original = self.svg.read_text(encoding="utf-8")
        for old, new, message in [
            ('id="cli"', 'id="ghost"', "ghost"),
            ('id="cli"', "", "missing nodes"),
            ("#02-flow", "#01-start", "must link"),
            ("</svg>", "<script>alert(1)</script></svg>", "unsupported SVG"),
            ("black", "url(https://invalid)", "URL"),
        ]:
            with self.subTest(new=new):
                self.svg.write_text(original.replace(old, new), encoding="utf-8")
                self.run_cli("build_site", error=message)

    def test_chapter_and_term(self):
        path = self.root / "guide/02-flow.md"
        path.write_text("# Flow\n", encoding="utf-8")
        self.run_cli(error="missing anchor #02-flow--node")
        path.unlink()
        self.run_cli(error="missing chapter")

    def test_secrets_and_unexpected_files(self):
        path = self.root / "guide/extra.md"
        fake = "sk-" + "X" * 32
        path.write_text(fake, encoding="utf-8")
        for script in ["validate_map", "build_site"]:
            self.assertNotIn(fake, self.run_cli(script, error="possible secret"))
        path.write_text("Read ~/.ssh/id_rsa", encoding="utf-8")
        self.run_cli(error="sensitive path")
        path.rename(path.with_suffix(".bin"))
        self.run_cli(error="unexpected or linked")

    def test_schema(self):
        for obj, key in [(self.facts, k) for k in ("tier", "goal", "flows", "snapshot", "modules")] + [
            (self.project, "learning"), (self.project["learning"]["levels"], "L6")
        ]:
            with self.subTest(key=key):
                old = obj.pop(key)
                self.save()
                self.run_cli(error=key)
                obj[key] = old
        self.node["line"] = 3
        self.save()
        self.run_cli(error="unexpected field line")

    def test_bad_references(self):
        for obj, field, bad, error in [
            (self.node, "module", "absent", "unknown module"),
            (self.node, "relative_path", "../guide/01-start.md", "repository-relative"),
            (self.node, "relative_path", "gone.py", "gone.py"),
            (self.facts["modules"][1], "id", "cli", "duplicate module"),
            (self.facts["modules"], 0, "cli", "expected object"),
        ]:
            with self.subTest(field=field):
                original = obj[field]
                obj[field] = bad
                self.save()
                self.run_cli(error=error)
                obj[field] = original

    def test_declarations(self):
        for ext, source, expected, rejected in [
            ("gd", """class_name Player
# func Fake():
var x = \"\"\"
func Fake():
\"\"\"
class Inner:
    static func Add(): pass
func Add(): pass
func run():
    Add()
    Add()
    OnlyCall()
""", {"Player": 1, "Inner": 6, "Inner.Add": 7, "Player.Add": 8, "run": 9},
             ["Fake", "OnlyCall", "Missing.Add", "Add"]),
            ("cs", """public class Outer
{
    public Outer() {} /* } public void Fake() {} */
    string s = @"{
    public void Fake() {}";
    public struct Inner {
        public static async Task<int> Add(int n) => Before.Add(n);
        public int Add(string s) => 2;
    }
    public override void Add() { Before.Add(); Add(); OnlyCall(); }
    public interface I { int Read(); }
}
""", {"Outer": 1, "Inner": 6, "Outer.Add": 10, "I.Read": 11, "Read": 11},
             ["Fake", "OnlyCall", "Before.Add", "Inner.Add", "Missing.Read", "Add"]),
        ]:
            path = self.root / ("file." + ext)
            path.write_text(source, encoding="utf-8")
            node = {"relative_path": path.name}
            with redirect_stdout(StringIO()):
                for symbol, line in expected.items():
                    self.assertEqual(locate(path, dict(node, symbol=symbol)), line)
                for symbol in rejected:
                    with self.assertRaisesRegex(ValueError, "same-line anchor"):
                        locate(path, dict(node, symbol=symbol))
                if ext == "cs":
                    self.assertEqual(locate(path, dict(node, symbol="Inner.Add", anchor="string s")), 8)
                    with self.assertRaisesRegex(ValueError, "7, 'Inner'.*8, 'Inner'"):
                        locate(path, dict(node, symbol="Inner.Add"))
                    path.write_text("class Outer { public void Add() {}", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "scope"):
                        locate(path, dict(node, symbol="Outer.Add"))

    def test_table_and_quote(self):
        page = self.root / "guide/reader-main.md"
        page.write_text(r"""# 表格
> 读 [流程](02-flow.md)
> <tag>

| 阅读顺序 | 要回答的问题 | 暂时跳过 |
| --- | --- | --- |
| 先读玩家输入 | 取消攻击由谁触发？ | 动画帧配置 |
| 再看状态变化 | 哪个状态被清空，下一次输入还会沿用吗？ | 角色皮肤和贴图加载 |
| [入口](01-start.md) | a\|b | `a|b` |

plain | text
```example
|a|b|
|---|---|
> literal
```
""", encoding="utf-8")
        self.run_cli("build_site")
        html = self.index.read_text(encoding="utf-8")
        for part in ('<th scope="col">阅读顺序', '<td>a|b</td>', '<td><code>a|b</code>',
                     '<blockquote>读 <a href="#02-flow">流程</a><br>&lt;tag&gt;', '<p>plain | text</p>',
                     '|a|b|\n|---|---|\n&gt; literal', 'id="reader-main"', 'href="#ui:main"'):
            self.assertIn(part, html)
        self.assertEqual(html.count("<table>"), 1)
        for row, error in [("|one|", ":3"), ("|x|y|z|", ":3"), ("[x](missing.md)|b", "missing anchor")]:
            page.write_text("a|b\n---|---\n" + row, encoding="utf-8")
            self.run_cli("build_site", error=error)

    def test_full_width_diagram_and_local_code_scroll(self):
        self.svg.write_text(self.svg.read_text(encoding="utf-8").replace(
            "300 60", "840 60").replace('x="180"', 'x="720"').replace('x="210"', 'x="750"'),
            encoding="utf-8")
        with (self.root / "guide/01-start.md").open("a", encoding="utf-8") as guide:
            guide.write("\n```example\n" + "X" * 300 + "\n```\n")
        self.run_cli("build_site")
        self.probe("""
        const vp=one('.diagram-viewport'), figure=one('figure');
        if(win.innerWidth===1440){
          check(vp.clientWidth>=840 && vp.scrollWidth===vp.clientWidth,'desktop original');
          one('[data-mode=actual]').click();
          check(vp.scrollWidth===vp.clientWidth,'actual width');
        }
        if(win.innerWidth===390){
          check(figure.dataset.view==='actual' && vp.scrollWidth===840,'mobile original');
          one('[data-mode=fit]').click();
          check(vp.scrollWidth===vp.clientWidth,'overview');
        }
        const levels=one('.levels').textContent;
        all('section details').forEach(d=>d.open=true);
        win.scrollTo(0,doc.body.scrollHeight);
        await tick();
        const code=one('.example pre');
        check(code.scrollWidth>code.clientWidth && doc.documentElement.scrollWidth<=win.innerWidth,
          'local source scroll');
        check(one('.levels').textContent===levels && !one('.resume'),'no grade change');
        """)

    def test_layout(self):
        self.svg.write_text("""<svg viewBox="0 0 620 260" font-size="18">
<g id="cli"><text x="10" y="40">入口</text></g>
<g id="flow"><text x="550" y="40"><tspan>流程</tspan></text></g></svg>""", encoding="utf-8")
        for name, attrs in [("explicit", 'width="200px" height="100"'), ("bbox", "")]:
            (self.root / f"diagrams/{name}.svg").write_text(
                f'<svg {attrs}><rect x="0" y="0" width="160" height="80"/></svg>', encoding="utf-8")
        (self.root / "guide/toc-nav.md").write_text("""# 导航
![显式](../diagrams/explicit.svg)
![测量](../diagrams/bbox.svg)
a|b|c|d
---|---|---|---
1|2|3|4
```python source=main.py
def main():
```
```example
abc
```
""", encoding="utf-8")
        self.run_cli("build_site")
        html = self.index.read_text(encoding="utf-8")
        for rule in ("prefers-reduced-motion", "pre:focus-visible", "svg a:focus-visible", "--ui-border:#6f8680"):
            self.assertIn(rule, html)
        self.probe("""
        const fit = one('[data-mode=fit]'), actual = one('[data-mode=actual]');
        const vp = one('.diagram-viewport'), table = one('.table-wrap');
        const narrow = win.innerWidth===390;
        const sizes = all('.diagram svg').slice(1).map(e=>e.getBoundingClientRect());
        check(sizes.length===2 && sizes[0].width===200 && sizes[0].height===100 &&
          sizes[1].width===160 && sizes[1].height===80,'fallback sizes');
        const checked = b => b.getAttribute('aria-pressed')==='true';
        const noOverflow = () => check(doc.documentElement.scrollWidth<=win.innerWidth,'page overflow');
        const font = () => Math.min(...all('svg text,svg tspan').filter(t=>t.textContent.trim()).map(t=>{
          const m=t.getScreenCTM();
          return Math.hypot(m.c,m.d)*parseFloat(style(t).fontSize);
        }));
        noOverflow();
        check(all('h1').length===1 && one('.skip-link').hash==='#ui:main' && one('main').id==='ui:main','headings');
        check(checked(actual)===narrow && checked(fit)!==narrow && font()>=14,'initial '+font());
        if(narrow){
          check(vp.scrollWidth>vp.clientWidth && table.scrollWidth>table.clientWidth,'local scroll');
          const toc=one('.toc-toggle');
          toc.click();
          check(toc.getAttribute('aria-expanded')==='true' && one('nav').offsetHeight,'toc');
          check(all('button:not(.fallback button),summary,nav a').every(e=>e.offsetHeight>=44),'target size');
          toc.click();
          check(!one('nav').offsetHeight,'close toc');
        }
        all('details').forEach(d=>d.open=true);
        noOverflow();
        const answer=one('.answer pre');
        check(answer.scrollWidth<=answer.clientWidth && style(answer).fontFamily===style(doc.body).fontFamily
          && style(answer).backgroundColor==='rgb(244, 249, 246)','answer');
        check(one('details.code.unverified') && one('details.example') &&
          style(one('details.source pre')).whiteSpace==='pre','fences');
        if(narrow) {
          vp.dispatchEvent(new win.KeyboardEvent('keydown',{key:'ArrowRight'}));
          check(vp.scrollLeft>0,'keyboard pan');
        }
        fit.click();
        win.dispatchEvent(new win.Event('resize'));
        check(checked(fit) && !checked(actual) && (!narrow || font()<14),'fit '+font());
        actual.click();
        noOverflow();
        check(checked(actual) && !checked(fit) && font()>=14,'actual');
        for (const [key,hash] of [['cli','#01-start'],['flow','#02-flow']]) {
          vp.scrollLeft=key==='flow'?vp.scrollWidth:0;
          const link=one('[data-module='+key+']');
          link.dispatchEvent(new win.MouseEvent('click',{bubbles:true,cancelable:true,view:win}));
          await tick();
          check(win.location.hash===hash && checked(actual),'link '+key+' '+win.location.hash);
        }
        win.scrollTo(0,doc.documentElement.scrollHeight);
        win.dispatchEvent(new win.Event('scroll'));
        check(one('nav [aria-current]').hash==='#toc-nav','last chapter');
        """)

    def test_copy_prompt(self):
        special = "\" ' <script> &"
        self.project["learning"]["blockers"] = ["旧卡点", "输入\n\t" + special]
        self.save()
        page = self.root / "guide/02-flow.md"
        page.write_text(page.read_text(encoding="utf-8").replace("# 流程", "# 标题 " + special), encoding="utf-8")
        subprocess.run([sys.executable, "-B", SCRIPTS / "build_site.py", ".", "--repo", "src"],
                       cwd=self.root, check=True, capture_output=True)
        html = self.index.read_text(encoding="utf-8")
        self.assertEqual(html.count("<script>"), 1)
        self.assertNotIn(str(self.root.parent), html)
        self.assertNotRegex(html, "innerHTML|execCommand")
        self.probe(r"""
        let value;
        const clipboard = mock => Object.defineProperty(win.navigator,'clipboard',{value:mock,configurable:true});
        clipboard({writeText:async s=>{value=s;}});
        one('.learning summary').click();
        const home=all('.learning .copy'), other=all('section .copy')[1];
        check(home.length===2 && one('.resume .copy').dataset.blocker==='旧卡点','blockers');
        home[1].click();
        await tick();
        const special = "\" ' <script> &";
        check(value.includes('输入 '+special) && !value.includes('旧卡点') && !/[\n\t]/.test(value),'special');
        check(value.includes(PROJECT_NAME) && !value.includes(PARENT) && value.includes('demo-1'),'project');
        check(one('[role=status][aria-live=polite]').textContent==='已复制','status');
        other.click();
        await tick();
        check(value.includes('02-flow「标题 '+special+'」') && !value.includes('输入'),'chapter');
        check(!/从入口沿|先预测|create_tutorial_flow|passed|通过|成绩|L6/.test(value),'leak');
        for (const mock of [{writeText:async()=>{throw Error('denied')}},undefined]) {
          clipboard(mock);
          home[0].click();
          await tick();
          const area=one('textarea');
          const selected=()=>doc.activeElement===area && area.selectionStart===0 && area.selectionEnd===area.value.length;
          check(win.innerWidth!==390 || all('.fallback button,textarea').every(e=>e.offsetHeight>=44),'fallback size');
          check(area.readOnly && selected() && area.value.includes('旧卡点'),'selection');
          check(doc.documentElement.scrollWidth<=win.innerWidth,'overflow');
          area.setSelectionRange(1,1);
          one('.select').click();
          check(selected(),'reselect');
          if(mock) area.dispatchEvent(new win.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
          else one('.close').click();
          check(one('.fallback').hidden && doc.activeElement===home[0],'restore focus');
        }
        """.replace("PROJECT_NAME", json.dumps(self.root.name)).replace("PARENT", json.dumps(str(self.root.parent))))

    def test_copy_without_blockers(self):
        self.run_cli("build_site")
        self.probe("""
        check(!one('.resume') && !one('header .copy'),'no previous session');
        check(all('header details').length===2 && all('details').every(d=>!d.open),'folded');
        for(const panel of all('header details')){
          panel.querySelector('summary').click();
          check(panel.open && all('section details').every(d=>!d.open),'independent panels');
          panel.querySelector('summary').click();
          check(!panel.open,'closed');
        }
        Object.defineProperty(win.navigator,'clipboard',{value:undefined});
        one('section .copy').click();
        await tick();
        const prompt=one('textarea').value;
        check(prompt.includes('01-start「入口」') && !prompt.includes('卡点'),'chapter only');
        """)

    def test_prediction_and_resume_snapshots(self):
        learning = self.project["learning"]
        self.facts["goal"] = "新增菜品（AI 学员模拟）"
        first = self.root / "guide/01-start.md"
        title = "01　" + "管理员保存菜品后顾客能点吗？" * 3
        first.write_text(first.read_text(encoding="utf-8").replace(
            "# 入口", "# " + title + "\n回包有编号吗？顾客能点吗？"), encoding="utf-8")
        for name in ("03-write", "04-stop", "05-history"):
            (self.root / f"guide/{name}.md").write_text(
                f"# {name[:2]}　检查调用结果\n[跨章](02-flow.md#node)", encoding="utf-8")
        learning.update(blockers=["追踪新菜 ID"], self_tests={"batch": "pending"})
        self.save()
        self.run_cli("build_site")
        self.probe("""
        check(one('h1').textContent==='新增菜品（AI 学员模拟）','goal');
        check(one('.resume p').textContent==='追踪新菜 ID' && all('.levels span').every(
          e=>e.textContent.includes('待学')),'initial blocker');
        const h=one('section h2'), q=one('section p'), copy=one('section .copy');
        check(q.textContent==='回包有编号吗？顾客能点吗？' &&
          q.getBoundingClientRect().bottom<=win.innerHeight,'questions visible');
        check(win.innerWidth!==390 || copy.getBoundingClientRect().top>=h.getBoundingClientRect().bottom,
          'long heading');
        check(doc.documentElement.scrollWidth<=win.innerWidth,'page overflow');
        """)
        learning.update(chapter="04-stop", blockers=["saveBatch 返回 false？"], self_tests={"batch": "review"})
        learning["levels"]["L1"] = "passed"
        self.save()
        self.run_cli("build_site")
        self.probe("""
        check(one('.resume a').hash==='#04-stop' && one('.resume a').textContent==='04　检查调用结果','resume');
        one('.learning summary').click();
        check(one('.learning').innerText.includes('待复核自测 · batch'),'review');
        one('.resume a').click();
        await tick();
        check(win.location.hash==='#04-stop','jump');
        doc.getElementById('04-stop').querySelector('a').click();
        await tick();
        check(win.location.hash==='#02-flow--node','cross chapter');
        """)
        self.check_prompts(".resume .copy", """
        check(one('.fallback').offsetWidth===one('.resume').clientWidth,'full width fallback');
        check(prompts[0]===prompts[1] && prompts[0].includes('saveBatch 返回 false？'),'blocker');
        """)
        learning.update(chapter="05-history", blockers=[], self_tests={"batch": "passed"},
                        levels={k: "passed" for k in learning["levels"]})
        self.save()
        self.run_cli("build_site")
        self.check_prompts(".resume .copy", """
        check(one('.resume a').hash==='#05-history' && !one('.learning .copy') &&
          one('.resume .copy').textContent==='复制续读提示','last chapter');
        check(prompts[0]===prompts[1] && prompts[0].includes('05-history「05 检查调用结果」') &&
          prompts[0].includes('demo-1') && !prompts[0].includes('卡点'),'resume without blocker');
        """)

    def test_static_inference_is_not_source_confirmation(self):
        self.node["evidence"] = "inferred"
        self.save()
        self.run_cli("build_site")
        header = self.index.read_text(encoding="utf-8").split("</header>")[0]
        self.assertIn("未经运行验证 · 0/2 经运行验证", header)
        self.assertNotIn("仅核对源码", header)

    def test_test_targets(self):
        self.project["learning"]["self_tests"] = {"q": "read"}
        for name, value in [("x", {"flows": ["run"]}), ("q", {}), ("q", {"flows": []}),
                            ("q", {"flows": ["ghost"]}), ("q", {"chapters": ["missing"]})]:
            self.facts["test_targets"] = {name: value}
            self.save()
            self.run_cli(error="test_targets")
        self.facts["test_targets"] = {"q": {"chapters": ["02-flow"], "flows": ["run"]}}
        self.save()
        self.run_cli("build_site")

    def diff(self, repo, *options, failure=False):
        def digest():
            return {p.relative_to(self.root): hashlib.sha256(p.read_bytes()).digest()
                    for p in self.root.rglob("*") if p.is_file()}

        self.save()
        before = digest()
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "diff_map.py",
                                 self.root, "--repo", repo, "--json", *options],
                                capture_output=True, encoding="utf-8")
        self.assertEqual(before, digest())
        if failure:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("重新确认基线", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_diff_impact(self):
        self.git("init", "-q")
        repo = self.root / "src"
        (repo / "a").mkdir()
        (repo / "a/中文 文件").write_bytes(b"before")
        (repo / "a/old").write_bytes(b"moved")
        old = self.commit()
        self.facts.pop("snapshot")
        self.facts["commit_sha"] = old
        self.facts["modules"][0]["paths"].append("a/")
        self.facts["flows"].append({"id": "related", "chapter": "01-start",
                                    "nodes": [dict(self.node, relative_path="main.py", module="cli")]})
        self.project["learning"]["self_tests"] = {"q": "review", "run": "read", "other": "passed"}
        (repo / "a/中文 文件").write_bytes(b"after")
        (repo / "flow.py").unlink()
        (repo / "a/old").rename(repo / "lost")
        (repo / "ab").mkdir()
        (repo / "ab/new").write_bytes(b"new")
        (repo / ".env").write_bytes(b"private")
        (repo / "new file").write_bytes(b"new")
        self.commit()
        self.assertEqual(self.diff(repo)["self_tests"]["run"], ["归属待确认"])
        self.facts["test_targets"] = {"q": {"flows": ["run"]}, "other": {"chapters": ["01-start"]}}
        result = self.diff(repo)
        self.assertEqual(result["uncovered"], ["ab/new", "lost", "new file"])
        self.assertEqual(set(result["chapters"]), {"01-start", "02-flow"})
        self.assertEqual(len(result["modules"]["cli"]), 2)
        self.assertIn("中文 文件", str(result["modules"]))
        self.assertIn("D flow.py 直接命中", str(result["flows"]["run"]))
        self.assertIn("关联模块 cli", str(result["flows"]["related"]))
        self.assertIn("flow.py", str(result["self_tests"]["q"]))
        self.assertIn("章节 01-start", str(result["self_tests"]["other"]))
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result, self.diff(repo))
        plain = subprocess.check_output([sys.executable, "-B", "-X", "utf8", SCRIPTS / "diff_map.py",
                                         self.root, "--repo", repo], encoding="utf-8")
        for marker in ("直接命中", "关联模块", "归属待确认", "未覆盖", "中文 文件"):
            self.assertIn(marker, plain)
        same = self.diff(repo, "--to", old)
        self.assertFalse(any(same[k] for k in ("modules", "flows", "chapters", "uncovered")))
        self.assertEqual(same["self_tests"], {"run": ["归属待确认"]})
        (repo / "main.py").write_bytes(b"dirty")
        self.facts["snapshot"] = "local"
        self.assertEqual(len(self.diff(repo)["warnings"]), 2)
        self.facts["commit_sha"] = "0" * 40
        self.diff(repo, failure=True)
        self.diff(self.root, failure=True)
        self.facts.pop("commit_sha")
        self.diff(repo, failure=True)

    def test_diff_subdirectory(self):
        self.git("init", "-q")
        parent = self.root / "src"
        repo = parent / "子 目录"
        repo.mkdir()
        (parent / "outside").write_bytes(b"incoming")
        (repo / "main.py").write_bytes(b"outgoing")
        self.facts.pop("snapshot")
        self.facts["commit_sha"] = self.commit()
        (parent / "ignore").write_bytes(b"new")
        self.commit()
        result = self.diff(repo)
        self.assertFalse(result["modules"] or result["uncovered"])
        (parent / "outside").rename(repo / "new 中文")
        (repo / "main.py").rename(parent / "moved")
        self.commit()
        (parent / "ignore").write_bytes(b"unrelated dirty")
        result = self.diff(repo)
        self.assertEqual(result["warnings"], [])
        self.assertIn("D main.py", str(result["modules"]))
        self.assertEqual(result["uncovered"], ["new 中文"])

    def test_quick_is_explicit(self):
        self.run_cli()
        self.svg.unlink()
        self.run_cli(error="architecture.svg")
        options = ("--quick",)
        self.run_cli(options=options, error="README.md")
        for folder in ("guide", "diagrams", "data"):
            shutil.rmtree(self.root / folder)
        page = self.root / "README.md"
        template = (SCRIPTS.parent / "templates/quick-readme.md").read_text(encoding="utf-8")
        page.write_text(template.replace("src/main.py", "main.py"), encoding="utf-8")
        self.assertIn("Quick", self.run_cli(options=options))
        self.run_cli(error="guide")
        for text, error in [
            ("# 开始\n- `main.py`", "入口"),
            ("## 入口\n## 其他\n- `main.py`", "入口"),
            ("```\n## 入口\n- `main.py`\n```", "入口"),
            ("## 入口\n- `main.py`\n- `gone`", "gone"),
            ("## 入口\n- `../README.md`", "repository-relative"),
            ("## 入口\n- `main.py` `flow.py`", "relative/path"),
            ("## 入口\n- `main.py`\n## 参数\nsk-" + "X" * 32, "possible secret"),
            ("## 入口\n- `.env`", "sensitive path"),
        ]:
            with self.subTest(error=error):
                page.write_text(text, encoding="utf-8")
                self.run_cli(options=options, error=error)

    def declaration(self, ext, source, name, anchor=""):
        path = self.root / ("fixture." + ext)
        path.write_text(source, encoding="utf-8")
        with redirect_stdout(StringIO()):
            return locate(path, dict(relative_path=path.name, symbol=name, anchor=anchor))

    def test_rc1_raw_delimiter(self):
        source = ('class Box {\n string s = """"\n """\n public void Fake() {}\n'
                  ' """";\n public void Real() {}\n}')
        with self.assertRaisesRegex(ValueError, "0 matches"):
            self.declaration("cs", source, "Box.Fake")
        self.assertEqual(self.declaration("cs", source, "Box.Real"), 6)
        with self.assertRaises(ValueError):
            self.declaration("cs", source.replace(' """";', ' """;'), "Box.Fake")

    def test_rc1_lambda(self):
        source = """class_name Player
var handler = (
    func Fake(): pass
)
func connect_signal():
    signal_a.connect(
        func Callback(): pass
    )
class Inner:
    var items = [
        func Nested(): pass
    ]
    static func Real(): pass
func Real(): pass
"""
        for symbol in ("Player.Fake", "Player.Callback", "Inner.Nested", "Fake"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, "0 matches"):
                self.declaration("gd", source, symbol)
        self.assertEqual(self.declaration("gd", source, "Inner.Real"), 13)
        self.assertEqual(self.declaration("gd", source, "Player.Real"), 14)

    def test_rc1_constraints(self):
        source = """class Box<T,U> where T : class where U : struct {
    public void F<A,B>() where A : class where B : struct {}
    class Inner<V> where V : class {
        public void Run() {}
    }
}"""
        with self.assertRaisesRegex(ValueError, "0 matches"):
            self.declaration("cs", source, "where")
        self.assertEqual(self.declaration("cs", source, "Box.F"), 2)
        self.assertEqual(self.declaration("cs", source, "Inner.Run"), 4)

    def test_rc1_tuple_overload(self):
        source = """class Box {
    public Box() {}
    public int Read(int n) => n;
    public (int x, int y) Read(string s) => (1,2);
}"""
        with self.assertRaisesRegex(ValueError, "2 matches"):
            self.declaration("cs", source, "Box.Read")
        self.assertEqual(self.declaration("cs", source, "Box.Read", "string s"), 4)
        self.assertEqual(self.declaration("cs", source, "Box.Read", "int n"), 3)
        self.assertEqual(self.declaration("cs", source, "Box"), 1)

    def test_rc1_parent_filter(self):
        self.git("init", "-q")
        parent = self.root / "src"
        repo = parent / "demo.db/src"
        repo.mkdir(parents=True)
        for name in ("main.py", "flow.py"):
            (parent / name).rename(repo / name)
        (parent / "incoming").write_bytes(b"outside")
        self.facts.pop("snapshot")
        self.facts["commit_sha"] = self.commit()
        (repo / "main.py").rename(parent / "moved")
        (repo / "flow.py").unlink()
        (parent / "incoming").rename(repo / "added")
        (repo / ".env").write_bytes(b"hidden")
        self.commit()
        result = self.diff(repo)
        self.assertEqual(set(result["modules"]), {"cli", "flow"})
        self.assertEqual(result["uncovered"], ["added"])
        self.assertNotIn(".env", str(result))

    def test_rc1_excerpt_dependency(self):
        self.git("init", "-q")
        repo = self.root / "src"
        (repo / "extra file.py").write_bytes(b"print(42)")
        self.facts.pop("snapshot")
        self.facts["commit_sha"] = self.commit()
        self.project["learning"]["self_tests"] = {"excerpt": "review"}
        self.facts["test_targets"] = {"excerpt": {"chapters": ["03-extra"]}}
        (self.root / "guide/03-extra.md").write_text(
            '```python source=main.py\ndef main():\n```\n'
            '```source="extra file.py"\nprint(42)\n```\n', encoding="utf-8")
        (self.root / "guide/04-example.md").write_text(
            '```example\n```python source=main.py\n```\n', encoding="utf-8")
        self.save()
        self.run_cli("build_site")
        (repo / "main.py").rename(repo / "elsewhere.py")
        (repo / "extra file.py").unlink()
        self.commit()
        result = self.diff(repo)
        self.assertIn("03-extra", result["chapters"])
        self.assertNotIn("04-example", result["chapters"])
        self.assertIn("main.py", str(result["chapters"]["03-extra"]))
        self.assertIn("extra file.py", str(result["self_tests"]["excerpt"]))
        self.assertEqual(self.diff(repo, "--to", self.facts["commit_sha"])["self_tests"], {})

    def test_rc1_prompt_paths(self):
        self.facts["snapshot"] = "build C:/Users/Private User/repo"
        self.project["learning"]["blockers"] = [
            r"检查 C:\Users\Private User\box.cs", "检查/home/PrivateUser/file",
            r"检查 \\server\PrivateShare\dir", "普通卡点"]
        (self.root / "guide/03-extra.md").write_text("# 参考 /Users/PrivateUser/a.cs", encoding="utf-8")
        self.save()
        self.run_cli("build_site")
        self.check_prompts(".copy", """
        check(prompts.every(s=>s.includes('local/project-onboarding') && !/Private|server|Users|C:/.test(s)),
              'absolute path in copy or fallback');
        check(prompts.filter(s=>s.includes('普通卡点')).length===2,'safe blocker lost');
        check(prompts.filter(s=>s.includes('03-extra')).length===2,'chapter lost');
        """)

    def test_rc1_touch_links(self):
        self.project["learning"]["chapter"] = "02-flow"
        self.save()
        self.run_cli("build_site")
        self.probe("""
        if(win.innerWidth===390){
          one('.evidence summary').click();
          const sizes=['.resume a','.evidence a'].map(s=>one(s).getBoundingClientRect().height);
          check(sizes.every(h=>h>=44),'touch heights '+sizes);
        }
        """)

    def test_rc1_chapter_copy_variants(self):
        (self.root / "guide/03-extra.md").write_text("正文", encoding="utf-8")
        self.run_cli("build_site")
        buttons = [attrs for tag, attrs in Document(self.index.read_text(encoding="utf-8")).tags
                   if tag == "button" and "data-title" in attrs]
        self.assertEqual([(b["data-chapter"], b["data-title"]) for b in buttons],
                         [("01-start", "入口"), ("02-flow", "流程"), ("03-extra", "03-extra")])

    def test_rc1_generic_return_call(self):
        source = "class Box { public Task<(int, int)> Read() => Load(); }"
        with self.assertRaisesRegex(ValueError, "0 matches"):
            self.declaration("cs", source, "Box.Load")
        self.assertEqual(self.declaration("cs", source, "Box.Read"), 1)

    def test_rc1_cast_calls(self):
        for cast in ("(int)", "((int, int))", "(Dictionary<int, int>)"):
            source = f"class Box {{\n int Run() =>\n {cast} Load();\n}}"
            with self.subTest(cast=cast), self.assertRaisesRegex(ValueError, "0 matches"):
                self.declaration("cs", source, "Box.Load")

    def test_rc1_file_constraints(self):
        source = "file sealed class Box<T,U> where T : class where U : struct { public void Run() {} }"
        self.assertEqual(self.declaration("cs", source, "Box.Run"), 1)
        with self.assertRaisesRegex(ValueError, "0 matches"):
            self.declaration("cs", source, "where")

    def test_rc1_prompt_boundaries(self):
        self.project["learning"]["blockers"] = [
            "/ My Project/Private", "-I/home/Private/include", "CFLAGS=-I/home/Private/include",
            "检查/项目 资料/Private", "检查/项目 资料/本机文件", "输入/输出", "源码 src/main.py", "请解释 输入/输出"]
        self.save()
        self.run_cli("build_site")
        self.check_prompts("header .copy", """
        check(prompts.every(s=>!/Private|本机文件/.test(s)), 'absolute path leaked');
        for (const safe of ['「输入/输出」','请解释 输入/输出','src/main.py']) {
          check(prompts.filter(s=>s.includes(safe)).length===2,'lost '+safe);
        }
        """)

    def check_prompts(self, selector, checks):
        self.probe("""
        let captured;
        const prompts=[];
        for (const mock of [{writeText:async s=>{captured=s;}}, undefined]) {
          Object.defineProperty(win.navigator,'clipboard',{value:mock,configurable:true});
          for (const button of all(""" + json.dumps(selector) + """)) {
            button.click();
            await tick();
            prompts.push(mock ? captured : one('textarea').value);
          }
        }
        """ + checks)

    def test_rc1_string_continuation(self):
        source = 'class_name Player\nvar text = \\\n    "hello"\nfunc Real(): pass\n'
        self.assertEqual(self.declaration("gd", source, "Player.Real"), 4)

    def test_rc1_attributes(self):
        source = ("[KnownType(typeof(int[]))] public class Box { "
                  "[XmlInclude(typeof(int[,]))] public void Run() {} }")
        self.assertEqual(self.declaration("cs", source, "Box.Run"), 1)

    def test_rc1_compact_tuple(self):
        source = "class Box {\npublic (int,int)Read(string s) => (1,2);\npublic int Read(int i) => i;\n}"
        with self.assertRaisesRegex(ValueError, "2 matches"):
            self.declaration("cs", source, "Box.Read")
        self.assertEqual(self.declaration("cs", source, "Box.Read", "string s"), 2)

    def test_rc1_region_overload(self):
        source = """class Box {
    int Read(int i) => i;
    #region Legacy
    [System.Obsolete] public int Read(string s) => 0;
    #endregion
}"""
        with self.assertRaisesRegex(ValueError, "2 matches"):
            self.declaration("cs", source, "Box.Read")
        self.assertEqual(self.declaration("cs", source, "Box.Read", "string s"), 4)
