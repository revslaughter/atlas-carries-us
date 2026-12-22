#!/usr/bin/env python3
"""A code index over Universal Ctags: where a name is defined, what a file holds.

    codeindex.py def NAME       one line per definition of NAME (exact match)
    codeindex.py outline FILE   the symbols of FILE, in line order
    codeindex.py status         the state of the index

Agents run this in place of reading whole files. It is the seam for a
later backend: the commands stay, what answers them can change.

Only Universal Ctags counts (`ctags --version` names it). The BSD ctags of
macOS and Exuberant Ctags count as absent. When ctags is absent, or the
`code_index` setting is "off", each command prints one line that says so and
exits 0, so that the caller falls back to `rg` without an error.

The tags file lives at `git rev-parse --git-path qizzical/tags`: never
committed, one for each worktree. It indexes the files of
`git ls-files --cached --others --exclude-standard` and no others. Each
command rebuilds it first when a listed file is newer than the tags file or
the file list changed. Nobody runs a rebuild by hand.
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

CTAGS_NAMES = ("ctags", "universal-ctags", "ctags-universal")


def _run(args, cwd=None, stdin=None):
    try:
        p = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True)
    except OSError:
        return 127, ""
    return p.returncode, p.stdout


def find_ctags():
    """The command of a Universal Ctags on PATH, or None."""
    for name in CTAGS_NAMES:
        rc, out = _run([name, "--version"])
        if rc == 0 and "Universal Ctags" in (out.splitlines() or [""])[0]:
            return name
    return None


def ctags_version(cmd):
    rc, out = _run([cmd, "--version"])
    return (out.splitlines() or [""])[0].strip() if rc == 0 else ""


def state(mode=None):
    """(kind, text): kind is "ready", "absent" or "off"."""
    mode = mode if mode is not None else config.SETTINGS.get("code_index", "auto")
    if mode == "off":
        return "off", 'code index: off (code_index is "off"); use rg'
    cmd = find_ctags()
    if not cmd:
        return "absent", "code index: Universal Ctags not found; use rg"
    return "ready", f"code index: {ctags_version(cmd)}"


def toplevel(cwd=None):
    rc, out = _run(["git", "rev-parse", "--show-toplevel"], cwd=cwd)
    return out.strip() if rc == 0 and out.strip() else None


def tags_path(top):
    rc, out = _run(["git", "rev-parse", "--git-path", "qizzical/tags"], cwd=top)
    if rc != 0:
        return None
    p = out.strip()
    return p if os.path.isabs(p) else os.path.join(top, p)


def listed_files(top):
    """The files to index: tracked or untracked, not ignored, and present."""
    rc, out = _run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=top)
    names = {n for n in out.split("\0") if n and "\n" not in n}
    return sorted(n for n in names if os.path.isfile(os.path.join(top, n)))


def _stale(top, tags, files):
    if not os.path.exists(tags):
        return True
    try:
        with open(tags + ".files", encoding="utf-8") as f:
            if f.read().split("\n")[:-1] != files:
                return True
    except OSError:
        return True
    built = os.stat(tags).st_mtime_ns
    for n in files:
        try:
            if os.stat(os.path.join(top, n)).st_mtime_ns >= built:
                return True
        except OSError:
            return True
    return False


def ensure(top, cmd):
    """Rebuild the tags file when it is stale. Returns its path, or None."""
    tags = tags_path(top)
    if not tags:
        return None
    files = listed_files(top)
    if not _stale(top, tags, files):
        return tags
    os.makedirs(os.path.dirname(tags), exist_ok=True)
    started = time.time_ns()
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(tags), prefix="tags.")
    os.close(fd)
    rc, _ = _run([cmd, "-f", tmp, "--tag-relative=no", "--fields=+nKsSZ", "--excmd=number",
                  "--sort=no", "-L", "-"], cwd=top, stdin="\n".join(files) + "\n")
    if rc != 0:
        os.unlink(tmp)
        return None
    # Stamp the tags file with the build start, not its end: a file saved
    # while ctags runs is then newer than the tags file and rebuilds next time.
    os.utime(tmp, ns=(started, started))
    os.replace(tmp, tags)
    with open(tags + ".files", "w", encoding="utf-8") as f:
        f.write("".join(n + "\n" for n in files))
    return tags


def parse(line):
    """One tags line as a dict, or None for a pseudo-tag or a bad line."""
    if line.startswith("!_TAG_") or not line.strip():
        return None
    parts = line.rstrip("\n").split("\t")
    if len(parts) < 3:
        return None
    excmd = parts[2]
    if excmd.endswith(';"'):
        excmd = excmd[:-2]
    t = {"name": parts[0], "file": parts[1], "kind": "", "line": 0, "scope": "", "signature": ""}
    if excmd.isdigit():
        t["line"] = int(excmd)
    for i, field in enumerate(parts[3:]):
        key, sep, val = field.partition(":")
        if not sep:
            if i == 0:
                t["kind"] = field  # a bare kind letter
            continue
        if key == "kind":
            t["kind"] = val
        elif key == "line":
            t["line"] = int(val) if val.isdigit() else t["line"]
        elif key == "signature":
            t["signature"] = val
        elif key == "scope":
            t["scope"] = val.partition(":")[2] or val
    return t


def read_tags(tags):
    out = []
    with open(tags, encoding="utf-8", errors="replace") as f:
        for line in f:
            t = parse(line)
            if t:
                out.append(t)
    return out


def fmt_def(t):
    s = f"{t['kind']} {t['file']}:{t['line']}"
    if t["scope"]:
        s += f" [{t['scope']}]"
    if t["signature"]:
        s += f" {t['name']}{t['signature']}"
    return s


def fmt_outline(t):
    s = f"{t['line']} {t['kind']} {t['name']}{t['signature']}"
    if t["scope"]:
        s += f" [{t['scope']}]"
    return s


def rel(top, path):
    """PATH as a name relative to the repository top."""
    return os.path.relpath(os.path.realpath(path), os.path.realpath(top)).replace(os.sep, "/")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    verb, rest = argv[0], argv[1:]
    if verb not in ("def", "outline", "status") or (verb != "status" and len(rest) != 1):
        print("usage: codeindex.py def NAME | outline FILE | status", file=sys.stderr)
        return 2
    kind, text = state()
    if kind != "ready" or verb == "status":
        print(text)
        return 0
    top = toplevel()
    if not top:
        print("code index: not a git repository; use rg")
        return 0
    tags = ensure(top, find_ctags())
    if not tags:
        print("code index: ctags failed to build the index; use rg")
        return 0
    syms = read_tags(tags)
    if verb == "def":
        hits = [t for t in syms if t["name"] == rest[0]]
        hits.sort(key=lambda t: (t["file"], t["line"]))
        print("\n".join(fmt_def(t) for t in hits) if hits else f"no definition of {rest[0]}")
    else:
        want = rel(top, rest[0])
        hits = sorted((t for t in syms if t["file"] == want), key=lambda t: t["line"])
        print("\n".join(fmt_outline(t) for t in hits) if hits else f"no symbols in {rest[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
