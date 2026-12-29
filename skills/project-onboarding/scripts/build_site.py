"""Build a standalone offline index.html from a validated Standard bundle."""

from html import escape
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time

from validate_map import TEMPLATES, branch_target, cli, scan, validate


def verification_badges(facts):
    total = verified = 0
    links = []
    for flow in facts["flows"]:
        nodes = flow["nodes"]
        pending = [n for n in nodes if n["evidence"] != "runtime-verified"]
        total += len(nodes)
        verified += len(nodes) - len(pending)
        if pending:
            reason = ("仅核对源码" if all(n["evidence"] == "source-confirmed" for n in pending)
                      else "未经运行验证")
            label = escape(flow.get("label", flow["id"]))
            links.append(f'<a href="#{branch_target(flow)}">{len(pending)} 处{label}{reason}</a>')
    status = "partial" if links else "runtime-verified"
    if verified:
        scope = escape(facts.get("verification_scope", "运行方式未注明 · "))
        count = f"{scope}覆盖 {verified}/{total} 条路径引用"
    else:
        status = "static-only"
        count = f"{total} / {total} 条路径引用未经运行验证"
    badges = f"<b>{status}</b><b>{count}</b>"
    if links:
        badges += '<div><b class="warn">' + " ｜ ".join(links) + "</b></div>"
    return status, badges


def learning_summary(learning):
    chapter = learning["chapter"]
    levels = " · ".join(f"L{i} {learning['levels'][f'L{i}']}" for i in range(1, 7))
    parts = [f'<a href="#{chapter}">上次续读 {chapter}</a> ｜ <small>{levels}</small>']
    for blocker in learning["blockers"]:
        parts.append(f"<div>当前卡点 · {escape(blocker)}</div>")
    reviews = [escape(k) for k, v in learning["self_tests"].items() if v == "review"]
    if reviews:
        parts.append("<div>待复核自测 · " + "、".join(reviews) + "</div>")
    return "".join(parts)


def is_locked(error):
    return isinstance(error, PermissionError) or getattr(error, "winerror", None) == 32


def retry_locked(operation, *args, **kwargs):
    for delay in (0, 0.05, 0.1, 0.2):
        if delay:
            time.sleep(delay)
        try:
            return operation(*args, **kwargs)
        except OSError as error:
            if not is_locked(error):
                raise
            last_error = error
    raise last_error


def replace_page(temporary, target):
    """Never truncate the last good page."""
    try:
        retry_locked(temporary.replace, target)
    except OSError as error:
        if not is_locked(error):
            raise
        state = "索引已更新，页面仍为旧版" if target.exists() else "未能创建页面"
        raise OSError(f"{state}，请关闭占用后重试构建。{target} ({error})") from error


def build(root, repo):
    """Validate and build index.html without executing project code."""
    project, nav, body = validate(root, repo)
    facts, learning = project["facts"], project["learning"]
    status, badges = verification_badges(facts)
    version = " · ".join(facts[k] for k in ("commit_sha", "snapshot") if k in facts)
    fields = {
        "title": escape(facts["goal"]), "version": escape(version),
        "learning": learning_summary(learning),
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
        replace_page(temporary, target)
    except BaseException:
        try:
            retry_locked(temporary.unlink, missing_ok=True)
        except OSError as error:
            print(f"未能清理临时文件 {temporary} ({error})", file=sys.stderr)
        raise
    print(f"{target} ({status})")


if __name__ == "__main__":
    cli(build)
