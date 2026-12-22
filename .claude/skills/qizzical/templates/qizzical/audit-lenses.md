# Audit lenses

This file holds the lenses of the adversarial audit
([`adversarial-review.md`](adversarial-review.md)). Your project owns it.
Edit the table and the briefs to fit your code base. The lenses below suit
a typical service with a data store, and you should change them.

An auditor gets one lens. A lens pairs an attacker's goal with the files
where the attack surface lies. The brief lists the questions that the
auditor must answer.

`.claude/skills/qizzical/scripts/audit.py lenses` reads this file, checks it, and prints it.
Run it after each edit. It rejects a file that breaks these rules:

1. The table has one row for each lens, with a unique number, a name, a
   goal, the main files, and a model.
2. The model reads `sonnet` or `opus`. Haiku never audits.
3. Each lens has a brief: a heading `### Lens N — Name`, then at least one
   numbered question. The number matches the table.
4. A brief without a row, and a row without a brief, both fail.

Write the main files as paths in backticks, as in the examples. The audit
lead uses them to split a lens when its file list grows too long for one
context. They also serve as hints: an auditor may read every file.

## 1. The table

| # | Lens | Attacker goal | Main files | Auditor model |
| - | ---- | ------------- | ---------- | ------------- |
| 1 | Security | Act as someone else; do what the role forbids; reach another user's data; read a secret | `src/` entry points, auth and session code, config | opus |
| 2 | Concurrency and state | Lose an update, orphan data, deadlock, or leak a worker | `src/` stores, transactions, locks, startup and shutdown | opus |
| 3 | Error handling and input | Crash, hang, or confuse the system with input; read internal text in an error | `src/` request decoding, paging, parameters, error mapping | sonnet |
| 4 | Data integrity and drift | Make two parts of the system disagree; break an invariant | `src/` shared interfaces and each implementation of them | sonnet |
| 5 | Operations and supply chain | Get code or secrets into the build or CI; run with too much privilege; pull an unpinned dependency | `Dockerfile`, `.github/workflows`, `scripts/`, dependency files, config defaults | sonnet |
| 6 | Test strength | Show a test that passes when the code is wrong | `tests/`, every test file, the CI coverage step | sonnet |

## 2. The briefs

Answer every question of your lens. For each, give a finding, or one line
that says why the code stays safe, with the file and line of the guard.

### Lens 1 — Security

1. Map every entry point (route, command, message handler, job) to the check
   that it makes before it acts. Which one checks nothing, checks the wrong
   thing, or checks the wrong object?
2. Can a user act on another user's data by changing an identifier? Try each
   identifier of each entry point.
3. Can a credential or token be forged, replayed after it expired, or used
   after its owner lost access (suspension, deletion, password change)?
4. Do login, registration, and password reset reveal which accounts exist,
   through a status, a message, or timing?
5. Can a user give themselves a role or a permission, or change a built-in
   role? Can anyone remove the last administrator?
6. Does a secret appear in code, logs, error messages, build layers, or CI
   output? Does a default secret stay weak or empty in production?
7. Does user input reach an interpreter without escaping: a query, a shell
   command, a file path, a template, HTML, or a redirect target?

### Lens 2 — Concurrency and state

1. Find a read followed by a write that does not run in one transaction or
   under one lock. Can two callers lose an update?
2. Find a false conflict (two unrelated writes that conflict under normal
   load) and a missing conflict (two writes that should conflict and do not).
3. Can a reader see the data of a writer that has not finished? Can one
   caller take the same lock twice and deadlock?
4. On shutdown, do requests in flight finish? Does a thread, task, or
   process leak?
5. Prove each claim with a test that runs many workers at once and repeats
   (use the race detector or thread checker of your language).

### Lens 3 — Error handling and input

1. Decoding: test size limits, unknown fields, wrong types, empty input, and
   huge values. Does any input give a crash or a server error?
2. Paging and numbers: try negative, zero, huge, and non-numeric values.
3. Identifiers: try invalid ones, ones of the wrong kind, and very long ones.
4. Can a client see internal text (a stack, a path, a query, a library
   message)? Does each failure map to the status or exit code that the
   documentation promises?
5. Does the code check every error? Find a swallowed error, a retry with no
   limit, and a call with no timeout.
6. Content: are lengths limited? Can control characters or null bytes get
   stored?

### Lens 4 — Data integrity and drift

1. Where one interface has two implementations (for example a memory store
   and a real one), run the shared tests on both. Find a behavior that
   differs and has no test: ordering, case, errors, missing identifiers,
   paging edges.
2. Deletes: can a delete leave an orphan (children, grants, assignments)?
3. Invariants: can any path break uniqueness, a tree, a count, or a total?
   Try two concurrent creates with the same unique value.
4. Drift: find two parts that solve the same problem in two ways (two
   validators, two error mappings, two date formats). Name the pair, and say
   which one the rules files prefer.
5. Does the documentation (README, API tables, comments) claim something that
   the code no longer does?

### Lens 5 — Operations and supply chain

1. Images and builds: does anything run as root? Do secrets sit in layers or
   in the build context? Are base images pinned?
2. Deploy files: published ports, health checks, volumes, handling of
   environment variables.
3. CI: its permissions, unpinned actions, secrets that a PR from a fork can
   read, and untrusted input inside `run:` lines.
4. Install and download scripts: checksums, TLS, and what runs as root.
5. Dependencies: run the audit tool of your package manager if the network
   allows. Otherwise list the versions and say so.
6. Config: unsafe defaults (a weak or missing secret, debug mode on,
   in-memory storage in production).

### Lens 6 — Test strength

1. Pick the 10 most important guards (authorization checks, uniqueness
   checks, transaction boundaries, error mapping). For each, remove the guard
   in your worktree and run the tests. A suite that still passes is a finding
   (a surviving mutant). Report the mutant as the reproduction.
2. Find tests that cannot fail: no assertion, an assertion on a stub, a
   swallowed error.
3. Find flaky patterns: wall-clock time, map ordering, shared state, sleeps.
4. Check that the end-to-end tests cover permission failures and error
   paths, not only the happy path.
