"""Run the standalone checker through its public CLI."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "skills/project-onboarding/scripts/check_html.py"
META = """<meta http-equiv="Content-Security-Policy" content="default-src 'none';
script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">"""
HEAD = f"<head>{META}</head>"


class CheckHTML(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.repo = self.folder / "源码 根"
        self.repo.mkdir()
        self.html = self.folder / "index.html"
        self.source = self.repo / "demo.py"
        self.source.write_bytes(b'    return 1\r\n    print("a  b")\r\nx < 2\n&amp;')

    def check(self, body, error=None, head=HEAD):
        self.html.write_text(head + body, encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(CHECK), str(self.html),
                                 "--repo", str(self.repo)], cwd=self.folder,
                                capture_output=True, text=True)
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("index.html:", result.stderr)
            self.assertIn(error, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        return result.stdout + result.stderr

    def test_highlight_and_single_entity_decode(self):
        self.check('''<pre data-source="demo.py"><code>
    <mark>return</mark> 1
    print("a  b")
x &lt; 2
&amp;amp;
  </code></pre><p>示意</p><pre data-example>return 2</pre>''')

    def test_exact_text(self):
        for text in ("return1", 'print("a b")', "return 1\nprint", "return 1\nx", "  ", "x &amp;lt; 2"):
            with self.subTest(text=text):
                self.check(f'<pre data-source="demo.py">{text}</pre>', "excerpt")

    def test_markers(self):
        for attrs in ("", 'data-source="demo.py" data-example', "data-example data-example"):
            self.check(f"<pre {attrs}>return 1</pre>", "<pre>")
        self.check("<pre data-example>oops", "unclosed")
        self.check('<pre data-source="demo.py">return<br> 1</pre>', "inline")

    def test_unsafe_sources(self):
        (self.folder / "outside").write_text("return 1")
        (self.repo / "sub").mkdir()
        for name in (self.source.as_posix(), "../outside", "sub/../demo.py", "C:demo.py",
                     "sub", "", "NUL", "demo.py:stream", "missing"):
            with self.subTest(name=name):
                self.check(f'<pre data-source="{name}">return 1</pre>', "<pre>")

    def test_link_escape_and_sensitive_alias(self):
        for dest in (self.folder / "outside", self.repo / ".env"):
            dest.write_text("return 1")
            link = self.repo / "alias"
            link.symlink_to(dest)
            self.check('<pre data-source="alias">return 1</pre>', "unsafe")
            link.unlink()

    def test_directory_link_escape(self):
        (self.folder / "other.py").write_text("return 1")
        (self.repo / "linked").symlink_to(self.folder, target_is_directory=True)
        self.check('<pre data-source="linked/other.py">return 1</pre>', "unsafe")

    def test_independent_excerpts_and_line_number(self):
        html = '<pre data-source="demo.py">return 1</pre>\n<pre data-source="demo.py">return 2</pre>'
        message = self.check(html, "excerpt")
        self.assertIn(f":{HEAD.count(chr(10)) + 2} <pre>", message)

    def test_malformed_or_missing_input(self):
        self.source.write_bytes(b"\xff")
        self.check('<pre data-source="demo.py">x</pre>', "unreadable")
        self.check('<pre data-source="demo.py"><span>x</span>', "unclosed")

    def test_sensitive_names(self):
        for name in (".env.local", ".ssh/config", "id_rsa", "credentials.json", "client.pem", ".git/config"):
            self.check(f'<pre data-source="{name}">x</pre>', "sensitive")

    def test_javascript_properties_are_not_files(self):
        self.check("""<script>if (e.key === 'Enter') console.log(b.dataset.key || '');</script>""")
        self.check('<script>const p = "client.key";</script>', "sensitive")
        self.check('<p>event.key</p>', "sensitive")
        self.check('<!-- old path: client.key -->', "sensitive")

    def test_local_paths(self):
        for path in (r"E:\Work\src", "Z:/demo", r"\\host\share", "file:///var/tmp",
                     "/Users/name", "/home/demo", "~/file", "/root/test", "E&#58;/demo"):
            self.check(f"<p>{path}</p>", "local path")

    def test_redaction(self):
        token = "ghp_" + "T" * 24
        for item in (token, "password=" + "T" * 24, "Bearer " + "T" * 24,
                     token[:7] + "<b>" + token[7:] + "</b>", "<!--" + token + "-->"):
            self.assertNotIn("T" * 10, self.check(item, "secret"))

    def test_policy(self):
        for head in ("", META, "<style></style>" + HEAD, "<script></script>" + HEAD,
                     HEAD.replace("base-uri", "other"), HEAD.replace("form-action", "other"),
                     HEAD.replace("default-src 'none'", "default-src *"),
                     HEAD.replace("script-src", "script-src https:; script-src"),
                     HEAD.replace("style-src", "img-src https:; style-src")):
            with self.subTest(head=head):
                self.check("x", "CSP", head)

    def test_internal_references(self):
        self.check('''<style>path{fill:url("#paint")}</style><a href="#source">代码</a>
        <svg xmlns="http://www.w3.org/2000/svg"><use href="#x"/></svg>
        <script>const message="https://example.org";</script>''')

    def test_resources(self):
        for html in ('<a href="https://example.org">', '<img src="a.png">', '<img srcset="//cdn/x">',
                     '<script src="local.js"></script>', '<iframe srcdoc="x">', '<object data="x">',
                     '<meta http-equiv="refresh" content="1">', '<base href="#">', '<form action="/">',
                     '<a href="#" ping="/x">', '<link href="main.css">', '<use xlink:href="icons#x"/>',
                     '<video poster="x">', '<button formaction="x">', '<a href="javascript:f()">',
                     '<set attributeName="href" to="/x">', '<img src="&#47;&#47;cdn/x">'):
            with self.subTest(html=html):
                self.check(html, "<" + html[1:].split()[0] + ">")

    def test_css(self):
        for css in ('@import "remote.css"', 'p{background:url(x)}', r'p{background:\75 rl(x)}',
                    'p{background:image-set("x" 1x)}'):
            self.check(f"<style>{css}</style>", "CSS")
        self.check('<div style="background:url(//example.org)">', "CSS")
        self.check('<path fill="url(x)">', "CSS")
