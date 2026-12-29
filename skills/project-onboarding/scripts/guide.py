"""Render the offline guide's Markdown subset and static SVG vocabulary."""

from html import escape
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree as ET

ID = r"[A-Za-z0-9_-]+"
HEADING = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+\{#(" + ID + r")\})?$")
INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)")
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
    return ET.tostring(root, encoding="unicode", method="xml")


def render_fence(info, snippet, location, check_excerpt):
    """Keep legacy unmarked fences readable without claiming a verified match."""
    kind, caption = "code", "查看源码 · 未逐字核对"
    if info == "answer":
        kind, caption = "answer", "核对答案"
    elif re.fullmatch(r"(?:[\w.+#-]+\s+)?example", info):
        kind, caption = "example", "示意片段"
    elif match := re.fullmatch(r'(?:[\w.+#-]+\s+)?source=(?:"([^"]+)"|([^\s"]+))', info):
        path = match[1] or match[2]
        check_excerpt(path, snippet, location)
        caption = f"逐字摘录 · {escape(path)}"
    elif not re.fullmatch(r"[\w.+#-]*", info) or info == "source":
        raise ValueError(f"{location}: invalid code fence, use source=path or example")
    return (f'<details class="{kind}"><summary>{caption}</summary>'
            f'<pre><code>{escape(snippet)}</code></pre></details>')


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
    nav, body = [], []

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
        body.append(f'<section id="{chapter}">')
        code = None
        listing = None
        for number, line in enumerate(text.splitlines() + [""], 1):
            if code is not None:
                if line.strip() == "```":
                    body.append(render_fence(info, "\n".join(code), location, check_excerpt))
                    code = None
                else:
                    code.append(line)
                continue
            item = re.match(r"^([-*]|\d+\.)\s+(.+)", line)
            kind = ("ol" if item[1].endswith(".") else "ul") if item else None
            if listing and listing != kind:
                body.append(f"</{listing}>")
                listing = None
            if item:
                if not listing:
                    listing = kind
                    body.append(f"<{listing}>")
                body.append(f"<li>{inline(item[2])}</li>")
            elif line.startswith("```"):
                info = line[3:].strip()
                location = f"guide/{chapter}.md:{number}"
                code = []
            elif heading := HEADING.fullmatch(line):
                marks, label, term = heading.groups()
                if len(marks) == 1:
                    title = label
                attr = ""
                if term:
                    anchor = f"{chapter}--{term}"
                    if anchor in anchors:
                        raise ValueError(f"{chapter}.md: duplicate anchor {term}")
                    anchors.add(anchor)
                    attr = f' id="{anchor}"'
                body.append(f"<h{len(marks)}{attr}>{inline(label)}</h{len(marks)}>")
            elif image := re.fullmatch(r"!\[([^\]]*)\]\(\.\./diagrams/(" + ID + r")\.svg\)", line):
                if image[2] not in diagrams:
                    raise ValueError(f"{chapter}.md: missing or repeated diagram {image[2]}")
                body.append(f"<figure>{diagrams.pop(image[2])}<figcaption>{escape(image[1])}</figcaption></figure>")
            elif line.strip():
                body.append(f"<p>{inline(line)}</p>")
        if code is not None:
            raise ValueError(f"{chapter}.md: unclosed code fence")
        body.append("</section>")
        nav.append(f'<a href="#{chapter}">{escape(title)}</a>')
    for page, target in links:
        if target not in anchors:
            raise ValueError(f"{page}.md: missing anchor #{target}")
    figures = [f"<figure>{svg}</figure>" for svg in diagrams.values()]
    return "\n".join(nav), "\n".join(figures + body)
