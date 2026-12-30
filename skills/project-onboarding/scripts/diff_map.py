"""Report commit impact on a Standard map without executing or updating the bundle."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from guide import excerpt_paths
from validate_map import SENSITIVE, check_rel_path, git_cmd, matches_path, read_folder, read_project_map


def changes(repo, old, target):
    def git(*args):
        return subprocess.check_output(git_cmd(repo) + list(args), stderr=subprocess.DEVNULL).decode("utf-8")

    def commit(revision):
        return git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip()

    before, after = commit(old), commit(target)
    prefix = git("rev-parse", "--show-prefix").removesuffix("\n")
    raw = git("diff", "--no-ext-diff", "--no-relative", "--name-status", "-z", "-M", before, after, "--")
    fields = iter(raw.split("\0")[:-1])
    files = {}
    for status in fields:
        first = next(fields)
        # Both endpoints matter. Filtering after splitting preserves cross-boundary moves.
        entries = [(first, "D"), (next(fields), "A")] if status.startswith("R") else [(first, status)]
        for name, kind in entries:
            if name.startswith(prefix):
                relative = name[len(prefix):]
                if not SENSITIVE.search(relative):
                    files[relative] = kind
    dirty = git("status", "--porcelain", "-z", "--untracked-files=all", "--", ".")
    return before, after, files, bool(dirty)


def report(root, repo, target):
    project = read_project_map(root)
    facts = project["facts"]
    if not facts.get("commit_sha"):
        raise ValueError("仅有 snapshot，缺少 commit_sha，请重新确认基线")
    try:
        old, new, files, dirty = changes(repo, facts["commit_sha"], target)
    except (OSError, subprocess.CalledProcessError, UnicodeError) as exc:
        raise ValueError("Git 仓库或提交不可用，请重新确认基线与目标版本") from exc

    warnings = []
    if "snapshot" in facts:
        warnings.append("旧 snapshot 的未提交差异不在提交比较内，须人工复核或重立基线")
    if dirty:
        warnings.append("当前工作区有未提交改动，清单仅比较提交")
    modules, flows, chapters = {}, {}, {}
    uncovered = []
    for path, kind in sorted(files.items()):
        covered = False
        for module in facts["modules"]:
            for pattern in module["paths"]:
                if matches_path(path, pattern):
                    covered = True
                    reason = f"{kind} {path} 命中 {pattern}"
                    modules.setdefault(module["id"], []).append(reason)
                    chapters.setdefault(module["chapter"], set()).add(reason)
                    break
        if not covered and kind == "A":
            uncovered.append(path)

    for flow in facts["flows"]:
        direct, related = set(), set()
        for node in flow["nodes"]:
            path, key = node["relative_path"], node["module"]
            if path in files:
                direct.add(f"{files[path]} {path} 直接命中节点")
            for reason in modules.get(key, []):
                related.add(f"关联模块 {key} · {reason}")
        reasons = direct or related
        if reasons:
            flows[flow["id"]] = sorted(reasons)
            chapters.setdefault(flow["chapter"], set()).update(reasons)

    # A chapter can quote a source without owning its module or a flow.
    if (root / "guide").exists():
        for label, text in read_folder(root.resolve(), "guide", ".md").items():
            for path in excerpt_paths(text, label):
                check_rel_path(path)
                if path in files:
                    chapters.setdefault(Path(label).stem, set()).add(f"{files[path]} {path} 逐字摘录")
    else:
        warnings.append("缺少 guide，无法核对源码摘录归属")

    tests = {}
    for key in sorted(project["learning"]["self_tests"]):
        mapping = facts.get("test_targets", {}).get(key)
        if not mapping:
            tests[key] = ["归属待确认"]
            continue
        reasons = {f"{kind} {name} · {reason}"
                   for field, kind, index in (("chapters", "章节", chapters), ("flows", "路径", flows))
                   for name in mapping.get(field, []) for reason in index.get(name, [])}
        if reasons:
            tests[key] = sorted(reasons)
    return {"from": old, "to": new, "warnings": warnings, "modules": modules,
            "chapters": {k: sorted(v) for k, v in chapters.items()}, "flows": flows,
            "self_tests": tests, "uncovered": uncovered}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--to", default="HEAD")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = report(args.bundle, args.repo, args.to)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(1, f"error: {exc}\n")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return
    print(result["from"], "→", result["to"])
    for warning in result["warnings"]:
        print("警告", warning)
    for field, label in (("modules", "模块"), ("chapters", "章节"), ("flows", "行为路径"),
                         ("self_tests", "自测"), ("uncovered", "未覆盖的新增或改名文件")):
        print(f"\n{label}")
        rows = result[field]
        for key in sorted(rows):
            print("-", key, " · ".join(rows[key]) if isinstance(rows, dict) else "")


if __name__ == "__main__":
    main()
