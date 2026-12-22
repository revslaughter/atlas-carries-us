"""Find the steps of a qizzical CI workflow that name a repository path which does not exist.

An old workflow can name a folder that a later version of the process removed
(for example `unittest discover -s scripts/agentic`). The install never
overwrites a workflow, so `qizzical doctor` and the install use this check.
"""
from __future__ import annotations

import re
from pathlib import Path

TEMPLATE = "skill/templates/github/qizzical.yml"
_PATH = re.compile(r"""(?<![\w./$:{}-])(?:\.claude/|scripts/)[\w./-]*[\w-]""")
_START = re.compile(r"""\bdiscover\b[^\n]*?(?<![\w-])-s\s+['"]?([\w][\w./-]*)""")
_NAME = re.compile(r"""^\s*-\s+name:\s*(.+?)\s*$""")
_JOB = re.compile(r"^  ([\w-]+):\s*$")


def missing_paths(root: Path, text: str) -> list[tuple[str, str]]:
    """Return (step, path) for each path of the workflow text that is not under root."""
    found: list[tuple[str, str]] = []
    job = step = ""
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        if m := _JOB.match(line):
            job, step = m.group(1), ""
        if m := _NAME.match(line):
            step = m.group(1).strip("\"'")
        paths = _PATH.findall(line) + _START.findall(line)
        for p in dict.fromkeys(paths):
            if "$" in p or (root / p).exists():
                continue
            entry = (f"{job}: {step}" if step else job or "workflow", p)
            if entry not in found:
                found.append(entry)
    return found


def check(root: Path) -> list[str]:
    """Return one message for each missing path of root's qizzical workflow."""
    wf = root / ".github" / "workflows" / "qizzical.yml"
    if not wf.exists():
        return []
    return [f"step '{step}' names {p}, which does not exist" for step, p in missing_paths(root, wf.read_text())]
