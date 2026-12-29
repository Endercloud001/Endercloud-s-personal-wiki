"""CLI smoke tests. The sample project is never imported or executed."""

import json
import os
from contextlib import redirect_stderr, redirect_stdout
from html import escape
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
from validate_map import cli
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

    def run_cli(self, script="validate_map", error=None, repo=None):
        previous = self.index.read_bytes() if self.index.exists() else None
        result = subprocess.run(
            [sys.executable, "-X", "utf8", SCRIPTS / f"{script}.py", self.root,
             "--repo", repo or self.root / "src"], capture_output=True, encoding="utf-8")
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
        for marker in ("static-only", "2 / 2", "updatePosition", "aria-current",
                       "查看源码", "核对答案", "L6 pending", "return create_tutorial_flow()"):
            self.assertIn(marker, html)
        tags = Document(html).tags
        ids = [a["id"] for _, a in tags if "id" in a]
        self.assertEqual(len(ids), len(set(ids)))
        links = [a["href"] for tag, a in tags if tag == "a"]
        self.assertIn("#02-flow--node", links)
        self.assertTrue(all(link.startswith("#") and link[1:] in ids for link in links))
        self.assertEqual({a["data-module"]: a["href"] for _, a in tags if "data-module" in a},
                         {"cli": "#01-start", "flow": "#02-flow"})
        self.assertEqual(sum(tag == "details" for tag, _ in tags), 2)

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
        self.assertIn("L1 skipped", header)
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
        self.assertIn("1 处自动重试仅核对源码", header)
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

    def test_open_answers_fit_in_browser(self):
        browser = next((exe for exe in (
            os.environ.get("CHROME_BIN"), shutil.which("chromium"), shutil.which("google-chrome"),
            "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
            "C:/Program Files/Google/Chrome/Application/chrome.exe",
        ) if exe and Path(exe).is_file()), None)
        if not browser:
            self.skipTest("set CHROME_BIN to a local Chromium browser")
        page = self.root / "guide/02-flow.md"
        with page.open("a", encoding="utf-8") as f:
            f.write("\n```answer\n" + "X" * 300 + "\n```\n")
        self.run_cli("build_site")
        # Separate frames give exact viewport widths even with a desktop minimum window size.
        src = escape(self.index.read_text(encoding="utf-8"))
        frames = "".join(f'<iframe width="{w}" srcdoc="{src}"></iframe>' for w in (390, 1024, 1440))
        probe = self.root / "probe.html"
        probe.write_text('<meta charset="utf-8">' + frames + """
<script>
onload = () => {
  for (const frame of document.querySelectorAll("iframe")) {
    const doc = frame.contentDocument;
    const folds = [...doc.querySelectorAll("details")];
    folds.forEach(d => d.open = true);
    const answers = folds.filter(d => d.querySelector("summary").textContent === "核对答案");
    if (answers.length !== 2 || answers.some(d => {
      const p = d.querySelector("pre");
      return !p.clientWidth || p.scrollWidth > p.clientWidth;
    })) return;
    const code = doc.querySelector("pre");
    if (doc.defaultView.getComputedStyle(code).whiteSpace !== "pre") return;
  }
  document.body.dataset.fit = "yes";
};
</script>""", encoding="utf-8")
        result = subprocess.run([browser, "--headless", "--dump-dom", "--no-first-run",
                                 "--disable-background-networking", "--disable-sync",
                                 "--host-resolver-rules=MAP * ~NOTFOUND",
                                 f"--user-data-dir={self.root / 'profile'}", probe.as_uri()],
                                capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr[-500:])
        self.assertTrue(b'<body data-fit="yes">' in result.stdout, "open answers overflow or source wraps")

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
        self.assertIn("L5 read", html)
        self.assertIn("&lt;script&gt;alert(0)&lt;/script&gt; {{body}}", html)
        self.assertEqual(html.count("<script>"), 1)
        self.facts["flows"][0]["nodes"][0]["evidence"] = "runtime-verified"
        self.facts["verification_scope"] = "真实运行"
        self.save()
        self.assertIn("runtime-verified", self.run_cli("build_site"))
        self.assertIn("真实运行覆盖 2/2 条路径引用", self.index.read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("git") and (SCRIPTS.parents[2] / ".git").exists(), "needs Git checkout")
    def test_commit_checked_against_checkout(self):
        repo = self.root / "checkout"
        subprocess.run(["git", "clone", "--quiet", "--local", "--shared", "--no-checkout",
                        SCRIPTS.parents[2], repo], check=True)
        subprocess.run(["git", "-C", repo, "restore", "--source=HEAD", "--staged", "--worktree",
                        "--", "tools/pocketflow/main.py", "tools/pocketflow/flow.py"], check=True)
        head = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()
        self.facts["commit_sha"] = head[:12]
        self.facts.pop("snapshot")
        for module, node in zip(self.facts["modules"], self.facts["flows"][0]["nodes"]):
            node["relative_path"] = "tools/pocketflow/" + node["relative_path"]
            module["paths"] = [node["relative_path"]]
        self.save()
        self.assertIn("create_tutorial_flow", self.run_cli(repo=repo))
        with (repo / "tools/pocketflow/main.py").open("a", encoding="utf-8") as source:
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
