"""Validate a Standard or Quick onboarding bundle against a local source tree (Python 3.10+)."""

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


def read_folder(root, folder, extension):
    files = {}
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
    return files


def read_bundle(root):
    files = {}
    for folder, extension in [("guide", ".md"), ("diagrams", ".svg"), ("data", ".json")]:
        files.update(read_folder(root, folder, extension))
    for required in ("data/project-map.json", "diagrams/architecture.svg"):
        if required not in files:
            raise ValueError(f"missing {required}")
    return files


def check_rel_path(name):
    if (any(part in {"", ".", ".."} for part in name.removesuffix("/").split("/"))
            or "\\" in name or ":" in name or Path(name).is_absolute()):
        raise ValueError(f"{name}: expected repository-relative path")


def matches_path(path, pattern):
    """Only a trailing slash grants ownership of descendants."""
    return path == pattern or (pattern.endswith("/") and path.startswith(pattern))


def source_path(repo, name):
    check_rel_path(name)
    path = (repo / name).resolve()
    if not path.is_relative_to(repo) or not (path.is_dir() if name.endswith("/") else path.is_file()):
        raise ValueError(f"{name}: missing, wrong kind or outside repository")
    return path


# Blank comments and literals without moving declaration lines or closing a type early.
QUOTED = r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*' '''
GD_MASK = re.compile(r"""#[^\n]*|(?P<q>"{3}|'{3})(?:\\.|(?!(?P=q)).)*?(?P=q)|""" + QUOTED.strip(), re.S)
CS_MASK = re.compile(r'(?m:^[ \t]*#[^\n]*)|//[^\n]*|/\*.*?\*/|(?P<raw>"{3,})(?!").*?(?:(?P=raw)|\Z)|@\$?"(?:""|[^"])*"|' + QUOTED.strip(), re.S)


def masked(pattern, text):
    def blank_literal(match):
        delimiter = match.groupdict().get("raw")
        if delimiter and not match[0][len(delimiter):].endswith(delimiter):
            raise ValueError("unclosed C# raw string, unreliable type scope")
        blank = re.sub(r"[^\n]", " ", match[0])
        # A literal alone can complete a backslash continuation. A comment cannot.
        if pattern is GD_MASK and not match[0].startswith("#"):
            return "0" + blank[1:]
        return blank

    return pattern.sub(blank_literal, text)


def gd_declarations(text):
    lines = masked(GD_MASK, text).expandtabs(4).splitlines()
    outer = next((m[1] for line in lines if (m := re.match(r"class_name\s+(\w+)", line))), "")
    stack = []
    depth = 0
    continued = False
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        # A named lambda inside an argument list remains an expression even
        # when a continuation line is aligned with the surrounding class.
        in_expression = depth > 0 or continued
        depth += sum(line.count(c) for c in "([{") - sum(line.count(c) for c in ")]}")
        continued = line.rstrip().endswith("\\")
        if depth < 0:
            raise ValueError("unbalanced GDScript expression")
        if in_expression:
            continue
        indent = len(line) - len(line.lstrip())
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if stack:
            header, owner, body = stack[-1]
            if body is None:
                stack[-1] = (header, owner, indent)
            elif indent != body:
                continue
        elif indent:
            continue
        else:
            owner = outer
        if match := re.match(r"\s*class_name\s+(\w+)", line):
            yield number, "", match[1]
        elif match := re.match(r"\s*class\s+(\w+)(?:\s+extends\s+[^:]+)?\s*:", line):
            yield number, owner, match[1]
            stack.append((indent, match[1], None))
        elif match := re.match(r"\s*(?:static\s+)?func\s+(\w+)\s*\(", line):
            yield number, owner, match[1]
    if depth or continued:
        raise ValueError("unclosed GDScript expression")


CS_MODIFIER = (r"(?:public|private|protected|internal|static|async|override|virtual|abstract|sealed|"
               r"partial|extern|unsafe|new|readonly|ref|file)")
CS_PREFIX = rf"(?:{CS_MODIFIER}\s+)*"
CS_TYPE = re.compile(CS_PREFIX + r"(?:record\s+)?(?:class|struct|interface)\s+(\w+)")
CS_METHOD = re.compile(
    CS_PREFIX + rf"(?!{CS_MODIFIER}\b)"
    r"(?!return\b|throw\b|new\b|await\b|yield\b|delegate\b)"
    r"(?:[\w.]+(?:<[^;{}=]+?>)?|(?P<tuple>\([^;{}=]+?\)))[\[\]?]*(?:\s+|(?<=[>)?\]]))(?P<name>\w+)(?:<[^()]+>)?\s*\("
)


def tuple_return(value):
    """Require a separator in the outer tuple, not in a cast's generic arguments."""
    depth = 0
    comma = False
    for token in value[1:-1]:
        if token in "(<[":
            depth += 1
        elif token in ")>]":
            depth -= 1
            if depth < 0:
                return False
        elif token == "," and depth == 0:
            comma = True
    return comma and depth == 0


def without_attributes(text):
    """Blank leading C# attributes before splitting scopes, including array arguments."""
    depth = 0
    start = True
    result = []
    for char in text:
        if char == "[" and (start or depth):
            depth += 1
        if depth:
            if char == "]":
                depth -= 1
            result.append("\n" if char == "\n" else " ")
        else:
            result.append(char)
            if not char.isspace():
                start = char in "{};"
    if depth:
        raise ValueError("unclosed C# attribute, unreliable type scope")
    return "".join(result)


def cs_declarations(text):
    # Only inspect direct type members. A method body pushes an unnamed scope.
    scopes = []
    pending = None
    expression_depth = None
    clean = masked(CS_MASK, text)
    if "/*" in clean:
        raise ValueError("unclosed C# comment, unreliable type scope")
    for number, line in enumerate(without_attributes(clean).splitlines(), 1):
        for part in re.split(r"([{};])", line):
            if part == "{":
                scopes.append(pending)
                pending = None
            elif part == "}":
                if not scopes:
                    raise ValueError("unbalanced C# type scope")
                scopes.pop()
                if expression_depth is not None and len(scopes) < expression_depth:
                    expression_depth = None
            elif part == ";":
                pending = None
                if expression_depth == len(scopes):
                    expression_depth = None
            elif part.strip():
                owner = scopes[-1] if scopes else None
                if expression_depth is not None:
                    continue
                if owner and "=>" in part:
                    expression_depth = len(scopes)
                if match := CS_TYPE.match(part.strip()):
                    pending = match[1]
                    yield number, owner, pending
                elif owner and (match := CS_METHOD.match(part.strip())):
                    if not match["tuple"] or tuple_return(match["tuple"]):
                        yield number, owner, match["name"]
    if scopes or pending:
        raise ValueError("unbalanced C# type scope")


DECLARATIONS = {".gd": gd_declarations, ".cs": cs_declarations}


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
    elif path.suffix.lower() in DECLARATIONS:
        text = path.read_text(encoding="utf-8-sig")
        lines = text.splitlines()
        if not re.fullmatch(r"(?:\w+\.)?\w+", symbol):
            raise ValueError(f"{label}: expected a declaration name or Type.Member")
        owner, _, name = symbol.rpartition(".")
        candidates = [(i, kind or "<file>") for i, kind, member in DECLARATIONS[path.suffix.lower()](text)
                      if name == member and (not owner or owner == kind) and anchor in lines[i - 1]]
        if len(candidates) != 1:
            raise ValueError(f"{label}: {symbol}: {len(candidates)} matches (line, type) {candidates}; "
                             "use Type.Member or a same-line anchor on a declaration")
        hits = [candidates[0][0]]
    else:
        exact = re.compile(r"(?<!\w)" + re.escape(symbol) + r"(?!\w)")
        hits = [i for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1)
                if anchor in line for _ in exact.finditer(line)]
    if len(hits) != 1:
        raise ValueError(f"{label}: {symbol}: {len(hits)} matches, expected 1 (lines {hits[:10]})")
    print(f"{label}:{hits[0]} {symbol}")
    return hits[0]


def git_cmd(repo):
    return ["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(repo)]


def check_version(repo, facts):
    if "commit_sha" not in facts:
        return
    git = git_cmd(repo)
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


def read_project_map(root, files=None):
    label = "data/project-map.json"
    path = root.resolve() / label
    if path.resolve() != path:
        raise ValueError(f"{label}: linked file")
    text = files[label] if files is not None else path.read_text(encoding="utf-8-sig")
    scan(text, label)
    try:
        project = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"data/project-map.json: {error}") from error
    # Scan decoded strings too, including JSON Unicode escapes.
    scan(json.dumps(project, ensure_ascii=False), "data/project-map.json")
    check_shape(project)
    learning = project["learning"]
    if (any("needs-unassisted-retest" in b for b in learning["blockers"])
            and learning["levels"]["L6"] != "review"):
        raise ValueError("learning.levels.L6 must be review while needs-unassisted-retest is open")
    for module in project["facts"]["modules"]:
        for name in module["paths"]:
            check_rel_path(name)
    for flow in project["facts"]["flows"]:
        for node in flow["nodes"]:
            check_rel_path(node["relative_path"])
    return project


def check_test_targets(project, chapters):
    facts = project["facts"]
    flows = {flow["id"] for flow in facts["flows"]}
    for key, target in facts.get("test_targets", {}).items():
        if key not in project["learning"]["self_tests"] or not target:
            raise ValueError(f"test_targets: unknown test or empty target for {key}")
        if set(target.get("chapters", [])) - chapters or set(target.get("flows", [])) - flows:
            raise ValueError(f"test_targets: unknown chapter or flow for {key}")


def validate(root, repo):
    """Check the project map, source locations and offline links without writing files."""
    files = read_bundle(root.resolve())
    project = read_project_map(root, files)
    check_test_targets(project, {Path(k).stem for k in files if k.startswith("guide/")})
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
            if not any(matches_path(relative, p) for p in owned):
                raise ValueError(f"{relative}: not covered by module {node['module']} paths")
            locate(path, node)
    targets = {name: module["chapter"] for name, module in modules.items()}
    chapters = [*targets.values(), project["learning"]["chapter"],
                *(flow["chapter"] for flow in facts["flows"])]
    branches = [(f["chapter"], branch_target(f)) for f in facts["flows"] if "anchor" in f]
    titles, body = render_guide(files, targets, chapters, partial(check_excerpt, repo), branches)
    scan(body, "rendered guide")
    return project, titles, body


def validate_quick(root, repo):
    """Check only the Quick README and its repository-relative entry list."""
    path = root.resolve() / "README.md"
    if path.resolve() != path or not path.is_file():
        raise ValueError("missing or linked README.md")
    text = path.read_text(encoding="utf-8-sig")
    scan(text, "README.md")
    repo = repo.resolve()
    found = active = fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line.startswith("```") and not active:
            fenced = not fenced
        if fenced or not line:
            continue
        if re.match(r"^#{1,6}\s", line):
            active = line == "## 入口"
        elif active:
            match = re.fullmatch(r"[-*]\s+`([^`]+)`", line)
            if not match:
                raise ValueError(f"README.md:{number}: expected - `relative/path` in 入口")
            entry = match[1]
            resolved = source_path(repo, entry)
            scan(resolved.relative_to(repo).as_posix(), "README.md")
            found = True
    if not found:
        raise ValueError("README.md: missing or empty ## 入口")
    print("Quick README.md OK")


def cli(action):
    parser = argparse.ArgumentParser(description=action.__doc__)
    parser.add_argument("bundle", type=Path, help="directory containing guide, diagrams and data")
    parser.add_argument("--repo", required=True, type=Path, help="source repository root")
    if action is validate:
        parser.add_argument("--quick", action="store_true", help="check only Quick README.md")
    args = parser.parse_args()
    if getattr(args, "quick", False):
        action = validate_quick
    try:
        action(args.bundle, args.repo)
    except (ValueError, OSError, SyntaxError, RecursionError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    cli(validate)
