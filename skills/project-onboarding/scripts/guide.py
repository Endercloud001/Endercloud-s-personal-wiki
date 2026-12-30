"""Render the offline guide's Markdown subset and static SVG vocabulary."""

from html import escape
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree as ET

ID = r"[A-Za-z0-9_-]+"
HEADING = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+\{#(" + ID + r")\})?$")
INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)")
SOURCE_FENCE = re.compile(r'(?:[\w.+#-]+\s+)?source=(?:"([^"]+)"|([^\s"]+))')
SVG_TAGS = set("svg g a title desc text tspan line rect circle ellipse path polyline polygon".split())
SVG_ATTRS = set("""
    viewBox width height x y x1 y1 x2 y2 dx dy cx cy r rx ry d points transform
    fill fill-opacity stroke stroke-width stroke-opacity stroke-dasharray stroke-linecap
    stroke-linejoin opacity font-size font-family font-weight text-anchor dominant-baseline
    role aria-label preserveAspectRatio
""".split())


def diagram(text, name, modules):
    """Only architecture nodes may link. Rebuild links from the validated module map."""
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise ValueError(f"{name}: DTD not allowed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError(f"{name}: {error}") from error
    if root.tag.removeprefix("{http://www.w3.org/2000/svg}") != "svg":
        raise ValueError(f"{name}: expected svg")
    architecture = name == "architecture"
    seen = set()
    for el in root.iter():
        el.tag = el.tag.removeprefix("{http://www.w3.org/2000/svg}")
        if el.tag not in SVG_TAGS:
            raise ValueError(f"{name}: unsupported SVG element {el.tag}")
        ident = el.attrib.pop("id", None)
        key = el.attrib.pop("data-module", None)
        if el.tag == "a" or (architecture and el.tag == "g" and ident):
            if ident and key is not None and ident != key:
                raise ValueError(f"{name}: conflicting module IDs {ident} and {key}")
            key = key or ident
            if not key:
                raise ValueError(f"{name}: link without module id")
        if key is not None:
            if not architecture or key not in modules or key in seen or el.tag not in ("g", "a"):
                raise ValueError(f"{name}: unknown or duplicate module {key}")
            seen.add(key)
            target = "#" + modules[key]
            if el.attrib.pop("href", target) != target:
                raise ValueError(f"{name}: {key} must link to {target}")
            el.tag = "a"
            el.set("data-module", key)
            el.set("href", target)
        for attr, value in el.attrib.items():
            if key and attr in ("data-module", "href"):
                continue
            if attr not in SVG_ATTRS or re.search(r"url\s*\(|[\\/:;@]", value, re.I):
                raise ValueError(f"{name}: unsupported SVG attribute or URL in {attr}")
    if architecture and modules.keys() - seen:
        raise ValueError(f"{name}: missing nodes {sorted(modules.keys() - seen)}")
    if root.find(".//a//a") is not None:
        raise ValueError(f"{name}: nested module links")
    box = re.split(r"[\s,]+", root.get("viewBox", "").strip())
    if len(box) == 4:
        root.set("data-size", " ".join(box[2:]))
    return ET.tostring(root, encoding="unicode", method="xml")


def figure(svg, caption):
    return ('<figure class="diagram"><div class="toolbar">'
            '<button type="button" data-mode="fit" aria-pressed="true">适应宽度</button>'
            '<button type="button" data-mode="actual" aria-pressed="false">原尺寸 1:1</button>'
            '<small></small></div><div class="diagram-viewport" tabindex="0" role="region" '
            f'aria-label="图示">{svg}</div><figcaption>{escape(caption)}</figcaption></figure>')


def cells(line):
    """Split outside inline code and escaped pipes, allowing optional outer pipes."""
    parts = [""]
    for token in re.findall(r"`[^`]+`|\\\||.", line.strip()):
        if token == "|":
            parts.append("")
        else:
            parts[-1] += "|" if token == r"\|" else token
    if len(parts) == 1:
        return []
    if not parts[0]:
        parts.pop(0)
    if not parts[-1]:
        parts.pop()
    return [part.strip() for part in parts]


def fences(lines, label):
    """Yield one-based opening/closing lines and metadata for top-level fences."""
    start = None
    for number, line in enumerate(lines, 1):
        if start is None:
            if line.startswith("```"):
                start = number
        elif line.strip() == "```":
            yield start, number, lines[start - 1][3:].strip()
            start = None
    if start is not None:
        raise ValueError(f"{label}:{start}: unclosed code fence")


def excerpt_paths(text, label):
    """Collect dependencies without resolving files at the newer revision."""
    for _, _, info in fences(text.splitlines(), label):
        if match := SOURCE_FENCE.fullmatch(info):
            yield match[1] or match[2]


def render_fence(info, snippet, location, check_excerpt):
    """Keep legacy unmarked fences readable without claiming a verified match."""
    kind, caption = "code unverified", "查看源码 · 未逐字核对"
    if info == "answer":
        kind, caption = "answer", "核对答案"
    elif re.fullmatch(r"(?:[\w.+#-]+\s+)?example", info):
        kind, caption = "example", "示意片段"
    elif match := SOURCE_FENCE.fullmatch(info):
        path = match[1] or match[2]
        check_excerpt(path, snippet, location)
        kind = "source"
        caption = f"逐字摘录 · {escape(path)}"
    elif not re.fullmatch(r"[\w.+#-]*", info) or info == "source":
        raise ValueError(f"{location}: invalid code fence, use source=path or example")
    return (f'<details class="{kind}"><summary>{caption}</summary>'
            f'<pre><code>{escape(snippet)}</code></pre></details>')


def chapter_copy(chapter, title, blocker=None, *, resume=False):
    extra = f' data-blocker="{escape(blocker)}"' if blocker else ""
    label = "复制续读提示" if resume else "复制本章提示"
    if blocker:
        label = "复制卡点提示"
    return (f'<button type="button" class="copy" data-chapter="{chapter}" '
            f'data-title="{escape(title)}"{extra}>{label}</button>')


def render_guide(files, modules, required, check_excerpt, branch_links):
    guides, diagrams = {}, {}
    for filename, text in files.items():
        name = PurePosixPath(filename).stem
        if filename.startswith("guide/"):
            guides[name] = text
        elif filename.startswith("diagrams/"):
            diagrams[name] = diagram(text, name, modules)
    for chapter in required:
        if chapter not in guides:
            raise ValueError(f"missing chapter: guide/{chapter}.md")
    anchors = set(guides)
    links = list(branch_links)
    titles, body = {}, []

    def inline(line):
        def replace(match):
            code, bold, label, url = match.groups()
            if code:
                return f"<code>{escape(code)}</code>"
            if bold:
                return f"<strong>{inline(bold)}</strong>"
            link = re.fullmatch(r"(?:(?:\./)?(" + ID + r")\.md)?(?:#(" + ID + r"))?", url)
            if not link:
                raise ValueError(f"{chapter}.md: unsupported link {url}")
            page, term = link.groups()
            target = (page or chapter) + ("--" + term if term else "")
            links.append((chapter, target))
            return f'<a href="#{target}">{escape(label)}</a>'

        result, start = [], 0
        for match in INLINE.finditer(line):
            result.extend((escape(line[start:match.start()]), replace(match)))
            start = match.end()
        return "".join(result) + escape(line[start:])

    for chapter, text in guides.items():
        if not re.fullmatch(ID, chapter) or "--" in chapter or not text.strip():
            raise ValueError(f"guide/{chapter}.md: empty chapter or invalid ID")
        title = chapter
        copy_added = False
        body.append(f'<section id="{chapter}">')
        listing = None
        lines = text.splitlines() + [""]
        blocks = {start: (end, info) for start, end, info in fences(lines, f"guide/{chapter}.md")}
        number = 0
        while number < len(lines):
            line = lines[number]
            number += 1
            item = re.match(r"^([-*]|\d+\.)\s+(.+)", line)
            kind = ("ol" if item[1].endswith(".") else "ul") if item else None
            if listing and listing != kind:
                body.append(f"</{listing}>")
                listing = None
            if number in blocks:
                end, info = blocks[number]
                snippet = "\n".join(lines[number:end - 1])
                body.append(render_fence(info, snippet, f"guide/{chapter}.md:{number}", check_excerpt))
                number = end
            elif line.startswith(">"):
                quote = [inline(line[1:].lstrip())]
                while lines[number].startswith(">"):
                    quote.append(inline(lines[number][1:].lstrip()))
                    number += 1
                body.append("<blockquote>" + "<br>".join(quote) + "</blockquote>")
            elif ("|" in line and number < len(lines) and (separator := cells(lines[number]))
                  and all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator)):
                header = cells(line)
                if len(header) != len(separator):
                    raise ValueError(f"guide/{chapter}.md:{number}: table header column count")
                body.append('<div class="table-wrap" tabindex="0" role="region" aria-label="数据表">'
                            '<table><thead><tr>')
                body.extend(f'<th scope="col">{inline(cell)}</th>' for cell in header)
                body.append("</tr></thead><tbody>")
                number += 1
                while "|" in lines[number] and not lines[number].startswith(("```", ">")):
                    row = cells(lines[number])
                    number += 1
                    if len(row) != len(header):
                        raise ValueError(f"guide/{chapter}.md:{number}: table row column count")
                    body.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>")
                body.append("</tbody></table></div>")
            elif item:
                if not listing:
                    listing = kind
                    body.append(f"<{listing}>")
                body.append(f"<li>{inline(item[2])}</li>")
            elif heading := HEADING.fullmatch(line):
                marks, label, term = heading.groups()
                attr = ""
                if term:
                    anchor = f"{chapter}--{term}"
                    if anchor in anchors:
                        raise ValueError(f"{chapter}.md: duplicate anchor {term}")
                    anchors.add(anchor)
                    attr = f' id="{anchor}"'
                level = min(6, len(marks) + 1)
                content = inline(label)
                # Prefer a clause boundary without splitting inline links or code.
                if level == 2 and "，" in label and not INLINE.search(label):
                    lead, question = label.split("，", 1)
                    content = f"<span>{escape(lead)}，</span><span>{escape(question)}</span>"
                heading_html = f"<h{level}{attr}>{content}</h{level}>"
                if level == 2 and not copy_added:
                    title = label
                    copy_added = True
                    body.append(f'<div class="chapter-head">{heading_html}{chapter_copy(chapter, title)}</div>')
                else:
                    body.append(heading_html)
            elif image := re.fullmatch(r"!\[([^\]]*)\]\(\.\./diagrams/(" + ID + r")\.svg\)", line):
                if image[2] not in diagrams:
                    raise ValueError(f"{chapter}.md: missing or repeated diagram {image[2]}")
                body.append(figure(diagrams.pop(image[2]), image[1]))
            elif line.strip():
                body.append(f"<p>{inline(line)}</p>")
        if not copy_added:
            body.append(chapter_copy(chapter, chapter))
        body.append("</section>")
        titles[chapter] = title
    for page, target in links:
        if target not in anchors:
            raise ValueError(f"{page}.md: missing anchor #{target}")
    figures = [figure(svg, name) for name, svg in diagrams.items()]
    return titles, "\n".join(figures + body)
