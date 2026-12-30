"""Build a standalone offline index.html from a validated Standard bundle."""

from html import escape
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time

from guide import chapter_copy
from validate_map import TEMPLATES, branch_target, cli, scan, validate


def verification_summary(facts, version):
    total = verified = 0
    source_only = True
    links = []
    for flow in facts["flows"]:
        nodes = flow["nodes"]
        pending = [n for n in nodes if n["evidence"] != "runtime-verified"]
        total += len(nodes)
        verified += len(nodes) - len(pending)
        label = escape(flow.get("label", flow["id"]))
        if pending:
            static = all(n["evidence"] == "source-confirmed" for n in pending)
            source_only &= static
            reason = "仅核对源码" if static else "未经运行验证"
            detail = f"{len(pending)} 处{reason}"
            if len(pending) < len(nodes):
                detail = f"{len(nodes) - len(pending)} 处经运行验证，" + detail
        else:
            detail = f"{len(nodes)} 处经运行验证"
        links.append(f'<li><a href="#{branch_target(flow)}">{label} · {detail}</a></li>')
    if verified:
        status = "runtime-verified" if verified == total else "partial"
        scope = escape(facts.get("verification_scope", "运行方式未注明 · "))
        count = f"{scope}覆盖 {verified}/{total} 条路径引用"
    else:
        status = "static-only"
        reason = "仅核对源码" if source_only else "未经运行验证"
        count = f"{reason} · 0/{total} 经运行验证"
    return status, (f'<details class="evidence" data-status="{status}"><summary>{count}</summary>'
                    f'版本 <code>{escape(version)}</code><p>共 {total} 条路径引用</p>'
                    f'<ul>{"".join(links)}</ul></details>')


def learning_summary(learning, titles):
    chapter = learning["chapter"]
    title = titles[chapter]
    blockers = learning["blockers"]
    tests = learning["self_tests"]
    levels = learning["levels"]
    labels = {"pending": "待学", "read": "已读", "passed": "通过", "review": "待复核",
              "failed": "未通过", "skipped": "跳过"}
    rows = "".join(f"<span>L{i} {labels[levels[f'L{i}']]}</span>" for i in range(1, 7))
    parts = ['<details class="learning"><summary>学习记录</summary>',
             f'<div class="levels">{rows}</div>']
    reviews = [escape(k) for k, v in tests.items() if v == "review"]
    if reviews:
        parts.append("<p>待复核自测 · " + "、".join(reviews) + "</p>")
    if blockers:
        parts.append("<ol>")
        for blocker in blockers:
            parts.append(f"<li>{escape(blocker)} {chapter_copy(chapter, title, blocker)}</li>")
        parts.append("</ol>")
    parts.append("</details>")
    resume = ""
    if blockers or chapter != next(iter(titles)) or any(
            state != "pending" for state in (*levels.values(), *tests.values())):
        first = blockers[0] if blockers else None
        question = f"<p>{escape(first)}</p>" if first else ""
        resume = (f'<div class="resume"><div>继续学习 <a href="#{chapter}">{escape(title)}</a>'
                  f'{question}</div>{chapter_copy(chapter, title, first, resume=True)}</div>')
    return "".join(parts), resume


def navigation(titles):
    items = []
    for chapter, title in titles.items():
        if match := re.fullmatch(r"([0-9]+)\s+(.+)", title):
            label = f'<span class="number">{match[1]}</span> <span>{escape(match[2])}</span>'
        else:
            label = escape(title)
        items.append(f'<a href="#{chapter}">{label}</a>')
    return "\n".join(items)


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
    project, titles, body = validate(root, repo)
    facts, learning = project["facts"], project["learning"]
    version = " · ".join(facts[k] for k in ("commit_sha", "snapshot") if k in facts)
    status, evidence = verification_summary(facts, version)
    record, resume = learning_summary(learning, titles)
    fields = {
        "project": escape(root.resolve().name, quote=True),
        "tier": escape(facts["tier"]),
        "title": escape(facts["goal"]), "version": escape(version),
        "learning": record, "resume": resume,
        "nav": navigation(titles), "body": body, "evidence": evidence,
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
