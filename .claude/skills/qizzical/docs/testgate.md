# The test gate

A story-first epic (`process.md`, section 8) writes every test before the
code. Without a gate, each of those tests fails until its WP merges, and CI
on the epic branch stays red. The gate keeps CI green. A test runs only when
the WP that makes it pass has said so.

The gate has three parts: a file, a helper that each test calls, and a
switch that CI sets. The helper depends on your language. This page gives
the rules that any helper follows, and one small example in Python.

## 1. The gate file

The `testgate_file` setting names the file, for example `testgate.txt` at the
repository root. It lists the WP IDs whose tests run.

1. Each line holds one ID, such as `Mod-4`.
2. A `#` starts a comment that runs to the end of the line.
3. A blank line means nothing.
4. An ID matches exactly, upper and lower case included.

```
# Work packages whose tests run.
# An implementer adds its own ID here, in the PR that makes its tests pass.
Mod-4
Mod-5   # sign-up
```

`pr-guard.py` reads this format too (rule "testgate"). Both readers must
agree, so do not extend the format in one place only.

## 2. The helper

Each test calls the helper first, with the ID of the WP that makes it pass.
The helper does three things, in this order:

1. If the strict variable (`testgate_env`) holds `1`, it returns. Every gate
   stands open.
2. It reads the gate file. If the file does not exist or cannot be read, the
   test fails. A broken gate must not hide a test, so the helper never skips
   in this case.
3. If the ID does not appear in the file, it skips the test. The skip message
   starts with the text of the `testgate_skip` setting, for example
   `testgate: Mod-4 is not in testgate.txt yet`.

Three more rules keep the helper honest:

1. It finds the gate file from its own location, not from the working
   directory, because test runners start in different folders.
2. It reads the file once for each test run.
3. Only test files call it. Production code never does.

Some runners group tests, as `describe` does in JavaScript. There the helper
returns the group function itself, or its skip form:
`gated("Mod-4")("sign-up form", () => { ... })`. The three steps stay the
same.

## 3. An example in Python

This helper uses `unittest`. A `pytest` run reports its `SkipTest` as a skip
too. Save it as `tests/testgate.py`, next to the tests, with the gate file one
folder above.

```python
"""tests/testgate.py: the test gate (.claude/skills/qizzical/docs/testgate.md)."""
import os
import unittest

STRICT_ENV = "TESTGATE_STRICT"
GATE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "testgate.txt")
_enabled = None


def enabled():
    """The set of WP IDs in the gate file. A missing file raises OSError."""
    global _enabled
    if _enabled is None:
        ids = set()
        with open(GATE_FILE, encoding="utf-8") as f:
            for line in f:
                wp_id = line.split("#", 1)[0].strip()
                if wp_id:
                    ids.add(wp_id)
        _enabled = ids
    return set(_enabled)


def require(wp_id):
    """Call this first in a gated test. It skips the test until `wp_id` is in
    the gate file. In strict mode it never skips."""
    if os.environ.get(STRICT_ENV) == "1":
        return
    if wp_id not in enabled():
        raise unittest.SkipTest(f"testgate: {wp_id} is not in {os.path.basename(GATE_FILE)} yet")
```

A gated test:

```python
import unittest
from testgate import require


class SignUp(unittest.TestCase):
    def test_a_new_user_can_sign_up(self):
        require("Mod-4")
        ...  # call only the contracts
```

`.claude/skills/qizzical/scripts/test_testgate_doc.py` runs this helper, so the page cannot
drift from working code.

## 4. The strict switch

In strict mode every gate stands open, and every test runs. CI sets strict
mode everywhere except for a PR into an epic branch and a push to one. So
the PR from `epic/<slug>` into `main` fails while any test of the epic
fails, whatever the gate file says.

1. Set `testgate_env` in `.qizzical/agentic.json` to the variable name that
   your helper reads. The local CI runner (`local-ci.py`) then gives each
   command that variable: `0` on a PR into an `epic/*` branch, `1` on any
   other base.
2. Set the same variable in your CI workflow. In GitHub Actions, put this on
   the job that runs the tests. `base_ref` holds the base branch of a PR and
   stays empty on a push, where `ref_name` holds the branch:

   ```yaml
   env:
     TESTGATE_STRICT: ${{ !startsWith(github.base_ref || github.ref_name, 'epic/') && '1' || '0' }}
   ```

## 5. The settings of an epic

Add these keys to `.qizzical/agentic.json`. Each defaults to nothing, so a
project without epics leaves them out.

```json
{
  "epic_protected": ["^features/", "^tests/", "^\\.github/", "^\\.claude/"],
  "testgate_file": "testgate.txt",
  "testgate_skip": "testgate:",
  "testgate_env": "TESTGATE_STRICT"
}
```

1. `epic_protected` lists the paths that only a `test/*` branch may change
   on a PR into an epic branch. List the stories, the tests, and the helper.
   Do not list the gate file: each WP adds its own ID to it.
2. A protected path stays closed to implementers. If an implementer must add
   a test of its own, keep that test outside the protected paths.
3. `testgate_skip` matters only when the `skips` setting matches the
   helper's skip call. Then the guard lets a line that holds this text pass.
   The Python example raises `unittest.SkipTest`, which the default `skips`
   do not match, so it works with or without the setting. Set it when you
   add a pattern to `skips` that matches your helper's call.

## 6. Other languages

Write the helper again in the language of the project. Keep to the three
steps of section 2 and the file format of section 1. This kit ships no
helper for Go, TypeScript, or any other language, because a helper depends
on its language and test runner, and a wrong helper hides tests.

When you write one, check it against the Python example:

1. A listed ID runs the test.
2. An unlisted ID skips it, with a message that starts with `testgate_skip`.
3. A missing gate file fails the test.
4. The strict variable set to `1` runs every test.
5. A comment, a blank line, and trailing text after `#` change nothing.
