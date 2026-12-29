"""Build a standalone offline index.html from a validated Standard bundle."""

from html import escape
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from validate_map import TEMPLATES, cli, scan, validate


def build(root, repo):
    """Validate and build index.html without executing project code."""
    project, nav, body = validate(root, repo)
    facts, learning = project["facts"], project["learning"]
    nodes = [node for flow in facts["flows"] for node in flow["nodes"]]
    pending = sum(n["evidence"] != "runtime-verified" for n in nodes)
    status = "runtime-verified"
    if pending:
        status = "static-only" if pending == len(nodes) else "partial"
    badges = f"<b>{status}</b>"
    if pending:
        badges += f'<b class="warn">{pending} / {len(nodes)} 个节点未经运行验证</b>'
    version = " · ".join(facts[k] for k in ("commit_sha", "snapshot") if k in facts)
    levels = " · ".join(f"L{i} {learning['levels'][f'L{i}']}" for i in range(1, 7))
    fields = {
        "title": escape(facts["goal"]), "version": escape(version),
        "learning": f"上次续读 {learning['chapter']} ｜ {levels}",
        "nav": nav, "body": body, "badges": badges,
    }
    template = (TEMPLATES / "reader.html").read_text(encoding="utf-8")
    html = re.sub(r"{{(\w+)}}", lambda m: fields[m[1]], template)
    scan(html, "index.html")
    target = root / "index.html"
    output = NamedTemporaryFile("w", encoding="utf-8", dir=root, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            output.write(html)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"{target} ({status})")


if __name__ == "__main__":
    cli(build)
