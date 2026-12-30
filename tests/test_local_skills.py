"""Exercise the public resolver CLI against a disposable Home Repo."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LocalSkillsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "中文 Home"
        (self.root / "tools").mkdir(parents=True)
        shutil.copy(ROOT / "tools/gateway.md", self.root / "tools")
        shutil.copy(ROOT / "tools/skills.py", self.root / "tools")
        shutil.copy(ROOT / "sources.json", self.root)
        self.upstream = self.skill("upstream/pstack/skills/tdd", "tdd")

    def skill(self, folder, name):
        path = self.root / folder / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"---\nname: {name}\n---\n", encoding="utf-8")
        return path.as_posix()

    def cli(self, *args, failure=False):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "tools/skills.py", *args],
            cwd=self.root, capture_output=True, encoding="utf-8",
        )
        if failure:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines() if args[0] == "install" else json.loads(result.stdout)

    def test_dynamic_discovery_and_explicit_selection(self):
        self.assertEqual(self.cli("list", "--source", "local"), [])
        (self.root / "skills/empty").mkdir(parents=True)
        path = self.skill("skills/my-copy", "tdd")
        local = self.cli("resolve", "local/tdd")
        self.assertEqual(local["path"], path)
        self.assertEqual(local["source"], "local")
        self.assertEqual(local["mode"], "explicit")
        self.assertEqual(self.cli("list", "--source", "local"), [local])
        original = self.cli("resolve", "pstack/tdd")
        self.assertEqual(original["path"], self.upstream)
        lock = json.loads((self.root / "sources.json").read_text(encoding="utf-8"))
        self.assertEqual(original["commit"], lock["pstack"]["commit"])
        self.assertEqual(original["source"], lock["pstack"]["url"])
        error = self.cli("resolve", "tdd", failure=True)
        self.assertIn("pstack/tdd", error)
        self.assertIn("local/tdd", error)
        self.skill("skills/new", "another")
        self.assertIn("local/another", self.cli("resolve", "another", failure=True))

    def test_duplicate_local_names_do_not_disable_upstream(self):
        self.skill("skills/first", "tdd")
        self.skill("skills/second", "TDD")
        for args in [("list",), ("resolve", "local/tdd")]:
            error = self.cli(*args, failure=True)
            for part in ("local/tdd", "first", "second"):
                self.assertIn(part, error)
        self.assertEqual(self.cli("resolve", "pstack/tdd")["path"], self.upstream)

    def test_isolated_gateway(self):
        name = "local/project-onboarding"
        for doc in ("README.md", "tools/gateway.md"):
            self.assertIn(name, (ROOT / doc).read_text(encoding="utf-8"))
        shutil.copytree(ROOT / "skills/project-onboarding", self.root / "skills/project-onboarding")
        home = self.root / "隔离 用户"
        args = ("install", "--home", home)
        paths = list(map(Path, self.cli(*args)))
        self.assertEqual(len(paths), 3)
        self.assertEqual(set(paths), {home / folder / "personal-wiki-skills/SKILL.md"
                                     for folder in (".agents/skills", ".claude/skills", ".gemini/config/skills")})
        original = paths[0].read_bytes()
        gateway = original.decode("utf-8")
        self.assertNotIn("Scope Gate", gateway)
        self.assertIn("offline interactive HTML", gateway)
        self.assertNotIn("{{", gateway)
        self.assertIn("<!-- managed by personal-wiki tools/skills.py -->", gateway)
        resolver = gateway.split('python "')[1].split('"')[0]
        local = json.loads(subprocess.check_output([sys.executable, "-B", resolver, "resolve", name], cwd=home))
        self.assertEqual(local["mode"], "explicit")
        self.assertEqual(Path(local["path"]), self.root / "skills/project-onboarding/SKILL.md")
        self.assertNotIn(name, [entry["id"] for entry in self.cli("list", "--mode", "auto")])
        self.cli(*args)
        self.assertTrue(all(p.read_bytes() == original for p in paths))
        paths[-1].write_bytes(b"private")
        self.assertIn("Existing unmanaged", self.cli(*args, failure=True))
        self.assertEqual(paths[-1].read_bytes(), b"private")
        paths[0].unlink()
        paths[0].symlink_to(paths[-1])
        self.assertIn("Existing link", self.cli(*args, failure=True))
        self.assertTrue(paths[0].is_symlink())
        self.assertEqual(paths[-1].read_bytes(), b"private")
