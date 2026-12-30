"""Check static tutorial excerpts and common privacy/offline hazards (Python 3.10+)."""

import argparse
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
import re
import sys
from urllib.parse import unquote

SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{16,}|AIza[\w-]{30,}|"
    r"(?i:\bbearer\s+[\w.-]{12,}|(?:api[_-]?key|password|secret|token)[\"']?\s*[:=]\s*"
    r"[\"']?[\w./+=-]{8,})"
)
SENSITIVE = re.compile(
    r"(?i)(?<![\w.-])(?:\.env(?:\.[\w.-]+)?|\.git|\.ssh|\.aws|\.runtime|\.venv|"
    r"node_modules|__pycache__|id_rsa|id_ed25519|credentials(?:\.json)?|"
    r"secrets?\.(?:json|ya?ml)|[\w.-]+\.(?:pem|key|p12|pfx|sqlite3?|db|log|zip))(?![\w.-])"
)
LOCAL = re.compile(
    r"(?i)(?<![a-z0-9_])[a-z]:[\\/]|\\\\[^\\/\s]+[\\/]|file:\s*[/\\]|"
    r"(?:^|[^\w.])(?:~|/home|/users|/root|/mnt/[a-z])[\\/]|%userprofile%|\$HOME/"
)
POLICY = {
    "default-src": "'none'", "base-uri": "'none'", "form-action": "'none'",
    "script-src": "'unsafe-inline'", "style-src": "'unsafe-inline'",
}
LINKS = {"src", "href", "xlink:href", "srcset", "imagesrcset", "poster", "action",
         "formaction", "ping", "background", "manifest", "srcdoc", "codebase",
         "archive", "lowsrc", "dynsrc"}
PAINT = {"fill", "stroke", "filter", "clip-path", "mask", "cursor", "marker",
         "marker-start", "marker-mid", "marker-end"}
# Keyboard events and dataset members look like key files in inline JavaScript.
JS_MEMBER = re.compile(
    r"""(?<![\w./\\'"])(?:[\w$]+(?:\.dataset)?\.key(?=\s*[)=!|,;?:])|console\.log(?=\s*\())"""
)


def safe_policy(value):
    seen = {}
    for directive in value.lower().split(";"):
        if not directive.strip():
            continue
        key, *values = directive.split()
        if key in seen or len(values) != 1 or values[0] not in ("'none'", POLICY.get(key)):
            return False
        seen[key] = values[0]
    return all(key in seen for key in ("default-src", "base-uri", "form-action"))


def external_css(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\\(?:([a-f0-9]{1,6})\s?|(.))",
                 lambda m: m[2] or chr(min(int(m[1], 16), 0x10ffff)), css, flags=re.I)
    if re.search(r"@import\b|\b(?:image-set|image|src)\s*\(", css, re.I):
        return True
    return any(not re.fullmatch(r"""(['"]?)#[^\s'"]+\1""", url.strip())
               for url in re.findall(r"\burl\s*\(([^)]*)\)", css, re.I))


def excerpt_matches(root, name, text):
    # Reject drive-relative paths, alternate data streams and Windows device names too.
    path = PureWindowsPath(name)
    if (not name or path.anchor or ":" in name or "\\" in name or "\0" in name
            or any(part in ("", ".", "..") or part.endswith((" ", "."))
                   or PureWindowsPath(part).is_reserved() for part in name.split("/"))
            or SENSITIVE.search(name)):
        return False
    file = (root / name).resolve(strict=True)
    if not file.is_relative_to(root) or not file.is_file():
        return False
    if SENSITIVE.search(file.relative_to(root).as_posix()):
        return False
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    nonempty = [i for i, line in enumerate(lines) if line.strip()]
    if not nonempty:
        return False
    excerpt = "\n".join(lines[nonempty[0]:nonempty[-1] + 1])
    return excerpt in file.read_text(encoding="utf-8")


class CheckError(ValueError):
    """Only these diagnostics are safe to print without revealing page data."""


class Tutorial(HTMLParser):
    def __init__(self, root):
        super().__init__(convert_charrefs=True)
        self.root = root
        self.policy = False
        self.in_head = False
        self.pre = None
        self.raw_tag = None
        self.visible = []

    def fail(self, message, tag=None, line=None):
        if tag and SECRET.search(tag):
            tag = "redacted"
        raise CheckError(f"{line or self.getpos()[0]} <{tag or 'document'}>: {message}")

    def privacy(self, value, tag):
        for pattern, reason in ((SECRET, "possible secret"), (SENSITIVE, "sensitive filename"),
                                (LOCAL, "local path")):
            match = pattern.search(value)
            if match:
                line = 1 if tag == "html" else self.getpos()[0]
                self.fail(reason, tag, line + value.count("\n", 0, match.start()))

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if len(a) != len(attrs):
            self.fail("duplicate attribute", tag)
        if tag == "head":
            self.in_head = True
        if tag == "body":
            self.in_head = False
        if tag == "meta":
            kind = a.get("http-equiv", "").strip().lower()
            if kind == "refresh":
                self.fail("redirect", tag)
            if kind == "content-security-policy":
                if not self.in_head or not safe_policy(a.get("content", "")):
                    self.fail("invalid CSP", tag)
                self.policy = True
        if tag in ("base", "iframe", "frame", "object", "embed", "applet", "portal"):
            self.fail("embedded document or base", tag)
        if tag in ("animate", "set", "animatetransform", "animatemotion"):
            if a.get("attributename", "").lower() in LINKS:
                self.fail("dynamic resource link", tag)
        if not self.policy and (tag in ("script", "style") or "style" in a
                                or any(k.startswith("on") for k in a)):
            self.fail("CSP must precede scripts and styles", tag)
        for key, value in a.items():
            self.privacy(unquote(value), tag)
            if key in LINKS and not (key in ("href", "xlink:href") and value.strip().startswith("#")):
                self.fail("resource or navigation", tag)
            if (key == "style" or key in PAINT) and external_css(value):
                self.fail("CSS resource", tag)
        if tag in ("script", "style"):
            self.raw_tag = tag
        if tag == "pre":
            if self.pre or ("data-source" in a) == ("data-example" in a):
                self.fail("expected exactly one of data-source or data-example", tag)
            self.pre = (self.getpos()[0], a.get("data-source"), [])
        elif self.pre and tag not in ("code", "span", "mark", "em", "strong", "b", "i", "samp", "a"):
            self.fail("only inline highlighting allowed in pre", tag)

    def handle_comment(self, data):
        self.privacy(data, "comment")

    def handle_data(self, data):
        if self.raw_tag == "script":
            data = JS_MEMBER.sub(" ", data)
        self.privacy(data, self.raw_tag or "text")
        if self.raw_tag == "style" and external_css(data):
            self.fail("CSS resource", "style")
        if self.pre:
            self.pre[2].append(data)
        self.visible.append(data)

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == self.raw_tag:
            self.raw_tag = None
        if tag == "pre":
            if not self.pre:
                self.fail("unexpected closing tag", tag)
            line, name, parts = self.pre
            self.pre = None
            if name is not None:
                try:
                    matched = excerpt_matches(self.root, name, "".join(parts))
                except (OSError, RuntimeError, ValueError):
                    matched = False
                if not matched:
                    self.fail("unsafe/unreadable source or nonmatching excerpt", tag, line)

    def check(self, raw):
        self.feed(raw)
        self.close()
        if self.pre:
            self.fail("unclosed excerpt", "pre", self.pre[0])
        if not self.policy:
            self.fail("missing CSP", "head")
        if self.raw_tag:
            self.fail("unclosed raw text element", self.raw_tag)
        if SECRET.search(raw) or LOCAL.search(raw):
            self.privacy(raw, "html")
        self.privacy("".join(self.visible), "text")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--repo", type=Path, required=True)
    args = parser.parse_args()
    label = args.html.name
    if SECRET.search(label):
        label = "[redacted]"
    try:
        if not args.repo.is_dir():
            raise OSError
        Tutorial(args.repo.resolve()).check(args.html.read_text(encoding="utf-8-sig"))
    except CheckError as error:
        print(f"{label}:{error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, AssertionError):
        print(f"{label}: unreadable HTML, invalid markup or repository", file=sys.stderr)
        return 1
    print(f"{label}: static checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
