# The Luau adapter

This file holds the decisions and the limits of the Luau adapter,
`adapters/luau`. [`../adapters.md`](../adapters.md) holds what every
adapter shares: the protocol, the tests, and how to ship an adapter.

## Luau (done)

The adapter reads Luau code for Roblox. It takes three things from two
libraries and one part of its own:

1. **Structure** comes from `full_moon`, the parser that Moonwave uses.
2. **Docs** come from Moonwave. The adapter links the `moonwave` crate and
   calls it on each file. It starts no other program.
3. **Meaning** comes from the adapter's own passes. No Luau type checker
   offers a stable library interface, so the adapter follows requires, tables,
   metatables and type annotations itself.

`cargo build --release -p acu-adapter-luau` puts the program beside `acu`.
The adapter never runs the code that it reads, and makes no network call. On
RbxUtil the counts sit in `examples/rbxutil/counts.json`.

Moonwave pins `full_moon`; both sit in `adapters/luau/Cargo.toml` at exact
versions. Move them together.

### What it reads

1. **Files.** Every `.luau` and `.lua` file under the root that `include`
   and `exclude` allow. Folders whose names start with a dot,
   `node_modules`, `Packages`, `ServerPackages` and `DevPackages` stay out.
2. **The Rojo project.** `default.project.json` at the root, or the file
   that the `project` option names. It gives each file its place in the
   game. Without it, the adapter resolves requires by path and by
   `script.Parent` only.
3. **Script kinds.** Rojo's suffixes tell them apart: `.server.luau`,
   `.client.luau` and `.plugin.luau` hold scripts, and other files hold
   modules. A file named `init` stands for its folder.
4. **Requires.** The adapter follows instance paths
   (`script.Parent.Store`, `game:GetService("ReplicatedStorage").Shared`,
   `:WaitForChild("Store")`), strings that start with `./`, `../` or
   `@self`, and aliases from `.luaurc`. A name from the dependencies in
   `wally.toml` counts as an external import.
5. **Test files** match the request's `tests` globs, by default `*.spec`
   and `*.test` files, `__tests__` folders and the `tests` folder at the
   root. A test means an `it` or `test` call, or a named function in the
   table that a test file returns. Test files give the `tests` section only.
6. **A syntax error** keeps its file out of the map, and a note names it.

### Options

| Option | Holds |
| --- | --- |
| `project` | The Rojo project file, relative to the root. |

### Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The Rojo project, or the root | `luau:proj:<name>` | `module`, "Rojo project" or "project" |
| A folder: the unit | `luau:dir:<path>` | `directory`, "folder" |
| A file | `luau:file:<path>` | `file`, "module", "server script" and so on |

A symbol's ID reads `luau:<project>/<path without extension>#<name>`, such
as `luau:lending/src/shared/Library#Library.borrow`. Luau lets a table and a
type share a name. The table keeps the plain ID, and the type gains
`@<path>:<line>`.

### Symbols

1. A table with `__index`, or one that serves as a metatable, counts as a
   class. Another table counts as a namespace.
2. `setmetatable({}, { __index = Base })` gives an `extends` edge.
3. A script counts as one function, because Roblox runs its top level. That
   function holds the calls that the script makes outside other functions.
4. An item counts as exported when the module returns it, or when a type
   carries `export`. A Moonwave comment also exports its item, unless it says
   `@private` or `@ignore`.

### Docs

1. **Moonwave comments** win: `--[=[ ]=]` and `---`. The doc takes the
   format `moonwave`. `@param`, `@return`, `@error`, `@since`, `@tag`,
   `@deprecated` and `@external` fill the fields of the same meaning.
   `@server`, `@client`, `@plugin`, `@yields` and `@readonly` become
   modifiers.
2. **Items that only a comment describes** (`@prop`, `@type`, `@interface`,
   `@function`) become symbols, with "documented" in `languageKind`.
3. **Types in comments** fill a signature where the code has no annotation.
   Their edges count as `heuristic`.
4. **Links** such as `[Library:borrow]` and code spans such as
   `Library.borrow` lead to the symbol.
5. **Markdown tables** become lists, one item per row, because the data
   format has no table.
6. **Plain comments** serve where no Moonwave comment stands: the `--` lines
   above a declaration, the comment after a field, and the comment that
   opens a file. The doc takes the format `plain`.
7. **Comments inside a table.** Moonwave 1.4.2 reads the comments above
   statements only. It skips a comment above a field of a table, without a
   message, and its site lacks the item. The adapter gives such a comment to
   Moonwave alone, so the map shows it. A note counts them for each file. A
   comment there that needs its code, such as one without `@prop`, serves as
   a plain comment.
8. **A class on a script.** A `@class` comment in a script documents the
   script. In a module that returns no named table, the class becomes a
   symbol of its own, and its doc also serves the file.
9. **A bad Moonwave comment** drops out alone. A note gives Moonwave's
   message, and the other comments of the file stay.

### Entry points

| Plugin | Finds | Kind |
| --- | --- | --- |
| `roblox-script` | Each script, named by its place in the game. | `job` |
| `roblox-remote` | Handlers on `OnServerEvent`, `OnClientEvent`, `OnServerInvoke` and `OnClientInvoke`, and `Event` and `OnInvoke` of bindables. | `message` |
| `roblox-loop` | Handlers on the events of `RunService`, and `BindToRenderStep`. | `job` |

A handler without a name belongs to the function that connects it, and the
entry point carries `inline`.

### Limits

1. A call through a value whose type the adapter cannot tell gives no edge.
   A note counts such calls.
2. Resolved edges count as `exact`, although the adapter's own passes, not
   a type checker, resolve them. They follow only names, requires,
   annotations and metatables that the code states.
3. Code at the top of a module gives no calls.
4. The adapter reads no `.rbxl`, `.rbxm` or `.model.json` file, so instances
   that only those hold stay out.
5. The release archives do not hold this adapter yet. Build it from a
   checkout.
