# Scrum plan, 2026-12-25 (revised with your answers)

## Your answers

| Question | Answer | What happens |
| --- | --- | --- |
| 1. Stuck slots | Release them | `/qizzical` runs `qizzical claim release 22`, `27` and `28`. `apply` cannot do this. |
| 2. PR #78 (C#) | "Merge and file separate issues for each" | `/qizzical` runs `qizzical decide 78 overrule` with your words, and merges. `apply` opens 3 issues. |
| 3. PR #79 (PHP) | Opus/high review; defects become blocking | The review runs now. This plan files no issue for PR #79. |
| 4. C# follow-ups in 0.2 | No, keep p2 | #88 and the 3 new issues are p2. |
| 5. Fold the follow-ups | Yes | #88 and #87 become WPs. Close #89, #90 and #91. |

Order: merge PR #78 first, then run `apply`. The new issues say `Regression of #78`.

## Standup

- Merged in the last week: Java (#77) and Luau (#84). The CI change #85 also merged. No issue closed in the last 7 days.
- PR #78 (C#): you chose to merge it. All its CI checks on 8f40dba pass. PR #79 (PHP): the Opus review runs now.
- Draft early work: PR #81 (Swift), #82 (C++), #83 (Kotlin). PR #81 has merge conflicts.
- Blocked: #86 on #22, #24 and #71. #23 on #22.
- #22, #27 and #28 carry `status:in-progress` and have no PR that qizzical counts. You chose to release them. Then #71 (p1) and #22 can start.
- Numbers since 2026-12-18: escapes none recorded; escalations by reason none (merged PRs only); first-round approval: no reviewed PRs; decisions none recorded.
- The last scrum comments are a few hours old. This plan changes the five new follow-ups and opens 3 issues.

## Ranking

| Priority | Issue | Reason | Action |
| --- | --- | --- | --- |
| p1 | #22 WP-15 C++ | Release 0.2 | keep; release the slot |
| p1 | #24 WP-16 C# | Release 0.2 | merge PR #78 (closes it) |
| p1 | #71 WP-22 `acu doctor` | Release 0.2 | keep |
| p1 | #86 WP-23 release packing | Release 0.2 | keep |
| p2 | #88 C# follow-ups | Users can meet missing routes and edges | -> WP (sonnet, medium, L2 no), after #24 |
| p2 | new issue: C# adapter: an unrelated `Map` call becomes a route (`bug`) | Wrong entry point on the map | open |
| p2 | new issue: C# adapter: declarations on one line share an ID (`bug`) | Two symbols with one ID | open |
| p2 | new issue: C# adapter: a test project can take all files of its folder (`bug`) | Empty map with no note | open |
| p2 | #87 PHP follow-ups | Users can meet wrong route names | -> WP (sonnet, medium, L2 no), after #26 |
| p2 | #26 WP-17 PHP | Out of 0.2 | keep; review of PR #79 runs |
| p2 | #23 WP-19 C | Blocked on #22 | keep |
| p2 | #70 WP-21 | Small clean-up | keep |
| p2 | #32 canvas finish | UI change; needs your look before a WP | keep |
| p3 | #27, #28, #29 (Kotlin, Swift, Ruby) | Out of 0.2 | keep; release the slots of #27 and #28 |
| -- | #2 Roadmap | Epic | keep |
| close | #91 | Folded into #88 | close, not planned |
| close | #89, #90 | Folded into #87 | close, not planned |

p0 and p1 hold 4 WPs, which equals `cycle_limit`. The merge of PR #78 closes #24 and leaves 3.

## WP drafts

<details><summary>#88 -> WP: C# adapter follow-ups</summary>

## Goal

Close the follow-ups of the PR #78 reviews (C# adapter), from #88 and #91.

## Depends on

#24 (WP-16, C# adapter)

## Owned files

- `adapters/csharp/src/Projects.cs`: which packages mark a test project, and linked files.
- `adapters/csharp/src/Emit.cs`: the outside bases of an enum.
- `adapters/csharp/src/Program.cs`: the message for an error that is no usage error.
- `adapters/csharp/src/Plugins.cs`: `MapMethods`, the `MapGroup` prefix of a field or property, and the doc comment of `Framework`.
- `adapters/csharp/tests/PartTests.cs`, `adapters/csharp/tests/FactTests.cs`, `adapters/csharp/tests/FixtureTests.cs`: the tests.
- `adapters/csharp/testdata/fixture/` and `adapters/csharp/testdata/golden/fixture.json`: new fixture cases.
- `examples/lending-csharp/counts.json`, `examples/todoapi/counts.json`: only when a count changes on purpose.
- `docs/adapters/csharp.md`: the decisions and the limits list.

## Acceptance criteria

- [ ] A library that references only `xunit.abstractions` or `NUnit.Analyzers` stays on the map as code, not as tests. A test covers both, and `docs/adapters/csharp.md` states which packages mark a test project.
- [ ] A linked file (`<Compile Include="../Shared/X.cs" />` or with `*.cs`) either binds calls from the linking project, or the limits list and a note of the run name it. A test covers the choice (#88, #91).
- [ ] `enum E : byte` lists nothing under `satisfies`. A test covers it.
- [ ] `--out` into a missing folder prints one message that starts with `acu-adapter-csharp:` and names the next step, with no stack trace (AGENTS.md rule 7). A test covers it.
- [ ] `MapMethods` with a non-literal method list, such as `new[] { HttpMethods.Get }`, gives a route or a note. A test covers it.
- [ ] A route builder held in a field or property keeps its `MapGroup` prefix, or a note counts the lost prefix. A test covers it.
- [ ] The doc comment of `Framework` states what the code does (rule 8).
- [ ] Lists stay sorted (rule 6). A golden file or count snapshot changes only on purpose, and the commit message says why (rule 15).
- [ ] `adapters/csharp/check.sh` passes in the adapter's image, CI runs `adapter-csharp.yml` on the PR, and `scripts/check.sh --quick` passes.

## Out of scope

- A change to the data format or to the viewer.
- MSBuild, restore or source generators.
- The release packing (WP-23).
- The three defects of PR #78 that have their own issues: an unrelated `Map` call as a route, a shared ID for declarations on one line, and a test project that takes all files of its folder.

</details>

<details><summary>#87 -> WP: PHP adapter follow-ups</summary>

## Goal

Close the follow-ups of the PR #79 reviews (PHP adapter), from #87, #89 and #90.

## Depends on

#26 (WP-17, PHP adapter)

## Owned files

- `adapters/php/src/Plugins/Laravel.php`: `singular`, `Route::resources` and `Route::singleton`, and the note for a registration that stays out.
- `adapters/php/src/Plugins/Symfony.php`: a `#[Route]` without a path.
- `adapters/php/src/Index.php`: promoted properties with only asymmetric visibility.
- `adapters/php/src/Extract.php`: the limits and the notes.
- `adapters/php/tests/MainTest.php`, `adapters/php/tests/ProjectTest.php`, `adapters/php/tests/FixtureTest.php`: the tests.
- `adapters/php/testdata/fixture/` and `adapters/php/testdata/golden/fixture.json`: new fixture cases.
- `examples/lending-php/counts.json`, `examples/laravelio/counts.json`: only when a count changes on purpose.
- `docs/adapters/php.md`: the limits list.

## Acceptance criteria

- [ ] `Route::resource('statuses', ...)` names the parameter `{status}`, and `movies` gives `{movie}`. A test covers `statuses`, `movies`, `categories` and `boxes`.
- [ ] A test covers an unknown plugin name, standard input that is not JSON, and a wrong protocol number. Each run exits non-zero with a message that starts with the program's name (AGENTS.md rule 7).
- [ ] `Route::resources([...])` and `Route::singleton` give routes, or the limits list in `docs/adapters/php.md` names each one that stays out.
- [ ] A resource route whose controller lacks an action is counted in a note, or the text in `docs/adapters/php.md` that promises a note changes.
- [ ] A Symfony `#[Route(name: ...)]` without a path serves the class prefix. A test covers it.
- [ ] `private(set) string $x` as a promoted constructor parameter makes a property symbol. A fixture case covers it.
- [ ] Lists stay sorted (rule 6). A golden file or count snapshot changes only on purpose, and the commit message says why (rule 15).
- [ ] `adapters/php/check.sh` passes in the adapter's image, CI runs `adapter-php.yml` on the PR, and `scripts/check.sh --quick` passes.

## Out of scope

- A change to the data format or to the viewer.
- Running Composer or the analysed code.
- The release packing.

</details>

The files of the #88 draft reach main with PR #78. The files of the #87 draft exist only on the branch of PR #79. Each WP stays blocked until its adapter merges.

## Open points

No question needs an answer. Check these two:

- **The 3 new issues are plain issues, not WPs.** `/qizzical` does not start them. They touch files that the #88 WP owns. A later scrum can turn them into a WP after #88, or you can ask to fold them into #88 now.
- **The overrule also sets aside one criterion of #24.** The last review marked "design record before the code" as not met, and your question did not name it. A merge accepts this deviation.

## Notes

- Status label to fix (only `/qizzical` sets it): #86 to `status:blocked`, #26 to `status:in-review`.
- The dry run of `plan.json` gives #88 the number WP-24 and #87 the number WP-25.
