"""Validate a Standard onboarding bundle against a local source tree (Python 3.10+)."""

import argparse
import ast
from functools import partial
import json
from pathlib import Path
import re
import subprocess
import tokenize

from guide import render_guide

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SCHEMA = json.loads((TEMPLATES / "project-map.schema.json").read_text(encoding="utf-8"))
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


def check_shape(value, rule=SCHEMA, location="project-map.json"):
    """Apply the small set of constraints used by the bundled schema only."""
    if "$ref" in rule:
        rule = SCHEMA["$defs"][rule["$ref"].split("/")[-1]]
    if "enum" in rule and value not in rule["enum"]:
        raise ValueError(f"{location}: expected one of {rule['enum']}")
    kind = rule.get("type")
    if kind and not isinstance(value, {"object": dict, "array": list, "string": str}[kind]):
        raise ValueError(f"{location}: expected {kind}")
    if kind == "string" and not re.search(rule["pattern"], value):
        raise ValueError(f"{location}: invalid or empty string")
    if kind == "array":
        if len(value) < rule.get("minItems", 0):
            raise ValueError(f"{location}: empty array")
        for i, item in enumerate(value):
            check_shape(item, rule["items"], f"{location}[{i}]")
    if kind == "object":
        for key in rule.get("required", []):
            if key not in value:
                raise ValueError(f"{location}: missing {key}")
        if "anyOf" in rule and not any(set(r["required"]) <= value.keys() for r in rule["anyOf"]):
            raise ValueError(f"{location}: missing commit_sha or snapshot")
        names = rule.get("propertyNames", {}).get("pattern")
        for key, item in value.items():
            child = rule.get("properties", {}).get(key, rule.get("additionalProperties"))
            if not child or (names and not re.fullmatch(names, key)):
                raise ValueError(f"{location}: unexpected field {key}")
            check_shape(item, child, f"{location}.{key}")


def scan(text, label):
    for pattern, reason in [(SECRET, "possible secret"), (SENSITIVE, "sensitive path")]:
        match = pattern.search(text)
        if match:
            line = text.count("\n", 0, match.start()) + 1
            raise ValueError(f"{label}:{line}: {reason}")


def read_bundle(root):
    files = {}
    for folder, extension in [("guide", ".md"), ("diagrams", ".svg"), ("data", ".json")]:
        directory = root / folder
        if directory.resolve() != directory:
            raise ValueError(f"{folder}: linked directory")
        for path in sorted(directory.iterdir()):
            label = f"{folder}/{path.name}"
            scan(label, folder)
            if (path.resolve() != path or not path.is_file() or path.suffix != extension
                    or (folder == "data" and path.name != "project-map.json")):
                raise ValueError(f"{label}: unexpected or linked file")
            text = path.read_text(encoding="utf-8-sig")
            scan(text, label)
            files[label] = text
    for required in ("data/project-map.json", "diagrams/architecture.svg"):
        if required not in files:
            raise ValueError(f"missing {required}")
    return files


def source_path(repo, name):
    if (any(part in {"", ".", ".."} for part in name.removesuffix("/").split("/"))
            or "\\" in name or ":" in name or Path(name).is_absolute()):
        raise ValueError(f"{name}: expected repository-relative path")
    path = (repo / name).resolve()
    if not path.is_relative_to(repo) or not (path.is_dir() if name.endswith("/") else path.is_file()):
        raise ValueError(f"{name}: missing, wrong kind or outside repository")
    return path


def locate(path, node):
    symbol = node["symbol"]
    anchor = node.get("anchor", "")
    label = node["relative_path"]
    if path.suffix == ".py":
        with tokenize.open(path) as source:
            text = source.read()
        tree = ast.parse(text, filename=label)
        lines = text.splitlines()
        hits = [n.lineno for n in ast.walk(tree)
                if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == symbol
                and (not anchor or anchor in "\n".join(lines[n.lineno - 1:n.end_lineno]))]
    else:
        exact = re.compile(r"(?<!\w)" + re.escape(symbol) + r"(?!\w)")
        hits = [i for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1)
                if anchor in line for _ in exact.finditer(line)]
    if len(hits) != 1:
        raise ValueError(f"{label}: {symbol}: {len(hits)} matches, expected 1 (lines {hits[:10]})")
    print(f"{label}:{hits[0]} {symbol}")


def check_version(repo, facts):
    if "commit_sha" not in facts:
        return
    git = ["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(repo)]
    try:
        head = subprocess.check_output(git + ["rev-parse", "--verify", "HEAD"],
                                       stderr=subprocess.DEVNULL).decode("ascii").strip()
        if not head.startswith(facts["commit_sha"].lower()):
            raise ValueError(f"facts.commit_sha does not match Git HEAD {head}")
        if "snapshot" not in facts:
            paths = [p for module in facts["modules"] for p in module["paths"]]
            changes = subprocess.check_output(
                git + ["status", "--porcelain", "--untracked-files=all", "--", *paths],
                stderr=subprocess.DEVNULL,
            )
            if changes:
                raise ValueError("module files differ from HEAD; record facts.snapshot")
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("cannot verify Git version; use snapshot for non-Git sources") from error


def branch_target(flow):
    return flow["chapter"] + ("--" + flow["anchor"] if "anchor" in flow else "")


def check_excerpt(repo, name, snippet, location):
    compact = "".join(snippet.split())
    if not compact:
        raise ValueError(f"{location}: empty excerpt")
    path = source_path(repo, name)
    scan(path.relative_to(repo).as_posix(), location)
    if not path.is_file():
        raise ValueError(f"{location}: expected source file {name}")
    if path.suffix == ".py":
        with tokenize.open(path) as source:
            text = source.read()
    else:
        text = path.read_text(encoding="utf-8-sig")
    if compact not in "".join(text.split()):
        raise ValueError(f"{location}: excerpt does not match {name} after removing whitespace")


def validate(root, repo):
    """Check the project map, source locations and offline links without writing files."""
    files = read_bundle(root.resolve())
    try:
        project = json.loads(files["data/project-map.json"])
    except json.JSONDecodeError as error:
        raise ValueError(f"data/project-map.json: {error}") from error
    # Scan decoded strings too, including JSON Unicode escapes.
    scan(json.dumps(project, ensure_ascii=False), "data/project-map.json")
    check_shape(project)
    learning = project["learning"]
    if (any("needs-unassisted-retest" in b for b in learning["blockers"])
            and learning["levels"]["L6"] != "review"):
        raise ValueError("learning.levels.L6 must be review while needs-unassisted-retest is open")
    repo = repo.resolve()
    facts = project["facts"]
    modules = {}
    for module in facts["modules"]:
        name = module["id"]
        if name in modules:
            raise ValueError(f"duplicate module id: {name}")
        modules[name] = module
        for path in module["paths"]:
            source_path(repo, path)
    check_version(repo, facts)
    flows = set()
    for flow in facts["flows"]:
        if flow["id"] in flows:
            raise ValueError(f"duplicate flow id: {flow['id']}")
        flows.add(flow["id"])
        for node in flow["nodes"]:
            if node["module"] not in modules:
                raise ValueError(f"{flow['id']}: unknown module {node['module']}")
            relative = node["relative_path"]
            path = source_path(repo, relative)
            if not path.is_file():
                raise ValueError(f"{path}: expected source file")
            owned = modules[node["module"]]["paths"]
            if not any(relative == p or (p.endswith("/") and relative.startswith(p)) for p in owned):
                raise ValueError(f"{relative}: not covered by module {node['module']} paths")
            locate(path, node)
    targets = {name: module["chapter"] for name, module in modules.items()}
    chapters = [*targets.values(), project["learning"]["chapter"],
                *(flow["chapter"] for flow in facts["flows"])]
    branches = [(f["chapter"], branch_target(f)) for f in facts["flows"] if "anchor" in f]
    nav, body = render_guide(files, targets, chapters, partial(check_excerpt, repo), branches)
    scan(body, "rendered guide")
    return project, nav, body


def cli(action):
    parser = argparse.ArgumentParser(description=action.__doc__)
    parser.add_argument("bundle", type=Path, help="directory containing guide, diagrams and data")
    parser.add_argument("--repo", required=True, type=Path, help="source repository root")
    args = parser.parse_args()
    try:
        action(args.bundle, args.repo)
    except (ValueError, OSError, SyntaxError, RecursionError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    cli(validate)
