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
        self.root = Path(temporary.name).resolve()
        (self.root / "tools").mkdir()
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
            [sys.executable, "tools/skills.py", *args],
            cwd=self.root, capture_output=True, text=True,
        )
        if failure:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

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
