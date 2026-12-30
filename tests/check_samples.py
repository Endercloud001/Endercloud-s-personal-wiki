"""Read-only B gate. Pass PixelGameDemo and AllMatters roots, in that order."""

from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/project-onboarding/scripts"))
from validate_map import locate

GD = r"(?m)^func\s+(\w+)\s*\("
CS = r"(?m)^\s*(?:public|internal|private|protected)\s+(?:static\s+|override\s+|async\s+)*(?:[\w.<>?]+)\s+(\w+)\s*\("


def check(root, rev, pattern, grammar, count, minimum):
    if not root.is_dir():
        print(rev, "NOT-RUN")
        return 3
    git = ["git", "--no-optional-locks", "-C", root]
    try:
        (root / "AGENTS.md").read_text(encoding="utf-8-sig")
        head = subprocess.check_output(git + ["rev-parse", "HEAD"]).decode().strip()
        if not head.startswith(rev) or subprocess.check_output(git + ["status", "--porcelain"]):
            print(head, "MISMATCH")
            return 3
    except (OSError, subprocess.CalledProcessError):
        print(rev, "NOT-RUN")
        return 3
    correct = refused = wrong = 0
    sentinel = False
    paths = sorted(root.glob(pattern))
    for path in paths:
        text = path.read_text(encoding="utf-8-sig")
        matches = list(re.finditer(grammar, text))
        counts = Counter(m[1] for m in matches)
        for m in matches:
            name = m[1]
            if counts[name] != 1:
                continue
            expected = text.count("\n", 0, m.start(1)) + 1
            node = dict(relative_path=path.relative_to(root).as_posix(), symbol=name)
            try:
                with redirect_stdout(StringIO()):
                    line = locate(path, node)
            except ValueError:
                refused += 1
                print("refused", path.name, name)
                continue
            if line == expected:
                correct += 1
            else:
                wrong += 1
                print("wrong", path.name, name, line, expected)
            if name == "cancel_attack_input" or (name == "Add" and "class BrillianceTracking" in text):
                if name == "Add":
                    with redirect_stdout(StringIO()):
                        qualified = locate(path, dict(node, symbol="BrillianceTracking.Add"))
                    if qualified != line:
                        return 1
                print(path.name, name, line)
                sentinel = line == (466 if grammar == GD else 22)
    print(head, len(paths), "files, correct/refused/wrong", correct, refused, wrong)
    if correct + refused + wrong != count or len(paths) != (1 if grammar == GD else 28):
        print("MISMATCH")
        return 3
    return int(correct < minimum or wrong != 0 or not sentinel)


if __name__ == "__main__":
    pixel, cards = map(Path, sys.argv[1:])
    sys.exit(max(check(pixel, "fd93b46", "scripts/actors/player.gd", GD, 101, 96),
                 check(cards, "5246246", "src/Cards/*.cs", CS, 70, 67)))
