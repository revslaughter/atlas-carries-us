#!/usr/bin/env python3
"""Remove files that qizzical once installed and no longer ships.

    qizzical cleanup [--dry-run]

It looks for:

1. retired agents in .claude/agents/ (RETIRED_AGENTS), and
2. old copies of the process (LEGACY), from before the skill.

It deletes each one that can come back: unedited since the install (its
digest is in the install manifest) or committed in git with no local change.
It keeps, and lists, a file with changes that only exist on this disk.
`--dry-run` only lists. The install runs step 1 by itself for unedited
agents, so most repos never need this command.

When you delete an agent from skill/agents/, add its name to RETIRED_AGENTS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

RETIRED_AGENTS = ("manager.md", "pr-reviewer-l2.md")
LEGACY = ("scripts/agentic", "docs/agentic", "orchestrate-kit", ".claude/agentic.json",
          ".claude/skills/orchestrate", ".claude/skills/scrum", ".claude/skills/coach",
          ".claude/skills/decisions", ".claude/skills/audit")
MANIFEST = Path(".claude/skills/qizzical/MANIFEST.json")


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tracked(root: Path) -> dict:
    """The digests of the agents that the install wrote, by file name."""
    m = root / MANIFEST
    return json.loads(m.read_text()).get("agents", {}) if m.exists() else {}


def leftovers(root: Path, keep=()) -> list[Path]:
    """Every retired agent and old copy that exists under root.

    keep: agent file names that the installed skill still ships (an older release tag can ship an
    agent that main has retired). They are not leftovers.
    """
    out = []
    agents = root / ".claude" / "agents"
    if not agents.is_symlink():  # a linked install: the source owns these files
        out += [agents / n for n in RETIRED_AGENTS if n not in keep and (agents / n).exists()]
    out += [root / rel for rel in LEGACY if (root / rel).exists() or (root / rel).is_symlink()]
    return out


def committed(root: Path, p: Path) -> bool:
    """True when git holds p as it is on disk, so a delete can be undone."""
    rel = str(p.relative_to(root))
    files = subprocess.run(["git", "ls-files", "--", rel], cwd=root, capture_output=True, text=True)
    if files.returncode != 0 or not files.stdout.strip():
        return False
    st = subprocess.run(["git", "status", "--porcelain", "--ignored", "--", rel], cwd=root,
                        capture_output=True, text=True)
    return st.returncode == 0 and not st.stdout.strip()


def unedited(p: Path, known: dict) -> bool:
    return p.is_file() and known.get(p.name) == digest(p)


def remove(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    else:
        p.unlink()


def clean(root: Path, *, dry: bool = False, say=print, only_unedited: bool = False, keep=()) -> int:
    """Delete the leftovers that can come back; return how many were kept. keep: as for leftovers."""
    known = tracked(root)
    kept = 0
    for p in leftovers(root, keep):
        rel = p.relative_to(root)
        is_agent = p.parent == root / ".claude" / "agents"
        ok = (is_agent and unedited(p, known)) or (not only_unedited and committed(root, p))
        if not ok:
            if not only_unedited:
                say(f"cleanup: kept {rel}: it has changes that git does not hold. Delete it yourself.")
            kept += 1
            continue
        if dry:
            say(f"cleanup: would delete {rel}")
            continue
        remove(p)
        say(f"cleanup: deleted {rel}")
    return kept


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="list, delete nothing")
    ap.add_argument("--root", type=Path, default=None, help="the repo root (default: this install's repo)")
    a = ap.parse_args(argv)
    if a.root is None:
        import config
        root = Path(config.ROOT)
    else:
        root = a.root.resolve()
    if not leftovers(root):
        print("cleanup: nothing to remove")
        return 0
    return 1 if clean(root, dry=a.dry_run) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
