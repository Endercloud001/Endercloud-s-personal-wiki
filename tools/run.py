"""Run a Home Repo CLI with paths relative to the caller."""

import argparse
import os
from pathlib import Path
import subprocess

tools = Path(__file__).resolve().parent
pocketflow = tools / "pocketflow"
python = pocketflow / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
repomix = tools / "repomix/node_modules/repomix/bin/repomix.cjs"

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("tool", choices=["repomix", "pocketflow"])
parser.add_argument("args", nargs=argparse.REMAINDER)
args = parser.parse_args()
if args.tool == "repomix":
    command = ["node", repomix]
    installed = repomix
else:
    command = [python, "-X", "utf8", pocketflow / "main.py", "--output", tools / "output"]
    installed = python
if not installed.is_file():
    parser.error(f"Install {args.tool} first using {tools / 'README.md'}")
raise SystemExit(subprocess.call([*command, *args.args]))
