"""Resolve versioned skill bundles and expose one shared entry point in local harnesses."""

import argparse
import json
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE_LOCK = ROOT / "sources.json"
GATEWAY = "personal-wiki-skills"
PROFILE_ROOTS = {
    "codex": ".agents/skills",
    "claude": ".claude/skills",
    "antigravity": ".gemini/config/skills",
    "deepseek": ".agents/skills",
}
ENTRY_POINTS = {"using-superpowers", "poteto-mode"}
REQUIREMENTS = {
    "garden-skills/figure-studio": "Node.js 18+ for scripts/fig.mjs.",
    "impeccable/impeccable": "Run scripts/impeccable.cmd on Windows from the resolved skill directory with the target project as cwd. First use may download the pinned engine.",
    "mattpocock/grill-me": "Needs mattpocock/grilling.",
    "pstack/bro": "See the separate backnotprop/bro project linked by upstream.",
    "pstack/teach": "Needs pstack/how and pstack/why.",
    "pstack/poteto-mode": "Needs workflow dependencies and the current harness's orchestration tools.",
    "superpowers/using-superpowers": "Plugin Skill tools vary by harness; use the local resolver for same-source Skills.",
}
AUTO = {
    "garden-skills/web-design-engineer",
    "impeccable/impeccable",
    "mattpocock/codebase-design",
    "mattpocock/diagnosing-bugs",
    "superpowers/systematic-debugging",
    "superpowers/verification-before-completion",
}
MANAGED = "<!-- managed by personal-wiki tools/skills.py -->"


def metadata(path):
    content = path.read_text(encoding="utf-8-sig")
    header = re.match(r"\A---\n(.*?)\n---(?:\n|$)", content, re.S)
    frontmatter = header.group(1) if header else ""
    name = re.search(r"""(?m)^name:[ \t]*(['"]?)([a-zA-Z0-9-]+)\1[ \t]*$""", frontmatter)
    return (
        name.group(2) if name else path.parent.name,
        bool(re.search(r"(?mi)^disable-model-invocation:\s*true\s*$", frontmatter)),
    )


def catalog(source_filter=None):
    sources = json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))
    local_names = {}
    for source, info in sources.items():
        if source_filter and source != source_filter:
            continue
        local = source == "local"
        base = ROOT / info["path"] if local else ROOT / "upstream" / source
        paths = base.glob("*/SKILL.md") if local else base.rglob("SKILL.md")
        for skill_path in sorted(paths):
            if not skill_path.is_file():
                continue
            name, explicit_only = metadata(skill_path)
            relative = skill_path.relative_to(base)
            if local:
                name = name.lower()
                if name in local_names:
                    raise SystemExit(f"Duplicate local/{name}: {local_names[name]} and {relative}")
                local_names[name] = relative
            identifier = f"{source}/{name}"
            mode = "explicit"
            if identifier in AUTO and not explicit_only:
                mode = "auto"
            if not local and name in ENTRY_POINTS:
                mode = "workflow"
            if not local and relative.parts[0] == "automations":
                mode = "requires-runtime"
            yield {
                "id": identifier,
                "path": skill_path.as_posix(),
                "upstream_path": relative.as_posix(),
                "source": source if local else info["url"],
                "commit": None if local else info["commit"],
                "mode": mode,
                "requirements": REQUIREMENTS.get(identifier),
            }


def install(harnesses, home):
    text = (ROOT / "tools" / "gateway.md").read_text(encoding="utf-8")
    text = text.replace("{{RESOLVER}}", (ROOT / "tools" / "skills.py").as_posix())
    text = text.replace("{{MANAGED}}", MANAGED)
    roots = {home / PROFILE_ROOTS[harness] for harness in harnesses}
    paths = sorted(root / GATEWAY / "SKILL.md" for root in roots)
    for path in paths:
        if path.parent.is_symlink() or path.is_symlink():
            raise SystemExit(f"Existing link: {path}")
        if path.exists() and MANAGED not in path.read_text(encoding="utf-8"):
            raise SystemExit(f"Existing unmanaged skill: {path}")
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            output.write(text)
            temporary = Path(output.name)
        temporary.replace(path)
        print(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--mode", choices=("auto", "explicit", "workflow", "requires-runtime"))
    listing.add_argument("--source", choices=json.loads(SOURCE_LOCK.read_text(encoding="utf-8")))
    commands.add_parser("resolve").add_argument("skill")
    installer = commands.add_parser("install")
    installer.add_argument("--home", type=Path, default=Path.home())
    installer.add_argument("--harness", nargs="+", choices=PROFILE_ROOTS, default=list(PROFILE_ROOTS))
    args = parser.parse_args()

    if args.command == "install":
        install(args.harness, args.home)
        return

    if args.command == "list":
        rows = [
            row for row in catalog(args.source)
            if not args.mode or row["mode"] == args.mode
        ]
        print(json.dumps(rows, ensure_ascii=True, indent=2))
        return

    name = args.skill.strip().lower()
    original = list(catalog(name.partition("/")[0] if "/" in name else None))
    rows = [row for row in original if row["id"] == name]
    if len(rows) != 1:
        candidates = [row["id"] for row in original if row["id"].endswith(f"/{name}")]
        hints = ", ".join(candidates)
        parser.error(f"Use a valid source/name. Candidates: {hints or 'see list'}")
    print(json.dumps(rows[0], ensure_ascii=True))


if __name__ == "__main__":
    main()
