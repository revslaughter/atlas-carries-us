# Lessons

What reviews of this repository keep finding. Implementers read this file
before they start; reviewers check each PR against it. The coach writes,
renews and deletes lessons from `qizzical lessons tally`
(`.claude/skills/qizzical/docs/process.md`, section 9.3). At most 15.

Each lesson is a `## <category>` heading (the tag of the review findings),
one or two sentences of what to do, and one line:
`Evidence: #<PR>, #<PR>. Written: YYYY-MM-DD. Expires: YYYY-MM-DD.`

## wrong-result
When code reads a source construct that it cannot follow (a value that is no literal, another common form such as `self::class` or an inherited attribute, a block or closure, an unreadable file), it writes a note that counts it; it never drops it silently or guesses. Before you push, probe each construct you read with its other common forms, not only the fixture's.
Evidence: #78, #79, #82, #111, #115. Written: 2026-12-26. Expires: 2027-03-26.

## criterion
Before you push, check each acceptance criterion of the issue with its own probe. Commit a file that a criterion wants "before the code" (a design record) first and alone, because no later commit can meet it.
Evidence: #78, #115. Written: 2026-12-26. Expires: 2027-03-26.
