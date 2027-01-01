# Plan: phase 6, the Ruby adapter

This plan turns issue #29 (WP-18) into work: it records the design of the Ruby
adapter before the code. WP-52 to WP-63 (#160 to #171) build it. Read
`AGENTS.md`, `docs/schema.md`, `docs/adapters.md`,
`docs/plans/adapter-issues.md` and `docs/adapters/luau.md` first.

Each number below comes from a run of 1 January 2027. "The trial run" and "The
fan-out cap" name the commands and the projects.

## Decisions

1. **Prism reads the code, from a Rust program.** Prism serves as the parser
   of Ruby itself since Ruby 3.4. Its authors publish it as a Rust crate:
   [`ruby-prism`][crate], version **2.3.0** (11 December 2026), licence MIT.
   The crate carries Prism's C source and compiles it with the `cc` crate. It
   needs no Ruby and no libclang. `adapters/ruby` becomes a member of the
   Cargo workspace, as `adapters/luau` did.
2. **The adapter resolves names itself.** Ruby ships no type checker, and the
   corpus carries no signatures. The adapter follows Ruby's documented rules for
   constants, ancestors and visibility. "Edges" says what counts as `exact`.
3. **The options that this record rejects:**

   | Rejected | Reason |
   | --- | --- |
   | A Ruby program with the Prism that Ruby bundles | The parser would change with the user's Ruby: 3.4.13 holds Prism 1.5.3, 4.0.10 holds 1.8.2, and 4.1.0 holds 2.3.0. Prism 2.0 renamed nodes. In 4.1.0, Prism moved to the bundled gems, so `ruby --disable=gems` cannot load it, and Bundler hides it from a project that does not name it. The Ruby of macOS, 2.6.10, has none. A version manager picks the Ruby by the working folder, so the mapped project would choose it. |
   | A Ruby program with a pinned `prism` gem | The gem holds a native extension: one build for each Ruby version and platform. |
   | `rubydex` 0.4.4 (Shopify, MIT) | It builds on the same crate and resolves constants and ancestors. Its documented interface lists method references without their targets, so the hard part stays. It needs Rust 1.99.1, and this project pins 1.97.1. It made twelve 0.x releases from May to October 2026. Look at it again when it reaches 1.0. |
   | `lib-ruby-parser` | Its last release (April 2024) knows the grammar of Ruby 3.1. |
   | Sorbet, Steep, or RBS alone | They need signatures. Sinatra, Rake, Thor, Grape, Rails, RSpec and lobsters hold no `.rbs` file and no `sig`. |
   | The parsers of YARD or RDoc | They find declarations and comments, and no calls. |
   | tree-sitter | A second grammar, which the authors of Ruby do not maintain. |

4. **The toolchain.** The workspace's Rust (1.97.1) and the C compiler of the
   `acu-toolchain` image build the crate. The adapter gets no `Dockerfile`, no
   `pins` file and no workflow: `scripts/check.sh` runs `adapters/ruby/check.sh`
   in the shared image, as for Luau. The release build crosses to all six
   platforms; the trial checked each one with `cargo zigbuild`.
5. **Dependencies.** `ruby-prism` =2.3.0, which brings `ruby-prism-sys` =2.3.0,
   and the crates that Luau uses: `anyhow`, `serde`, `serde_json`, and
   `jsonschema` for tests. This record asks for no other one.
6. **The Ruby version** (open question 3). No image pins a Ruby, because the
   adapter runs none. The adapter parses every file with the newest grammar that
   the crate knows, Ruby 4.1. In 7,030 files of six projects, that grammar
   refused two, and both hold an error on purpose. So code for an older Ruby
   stays on the map. A file that the grammar refuses stays out, and a note
   names it. To map newer syntax, raise the crate's version.
7. **The doc format: `markdown`.** The schema has no `yard` or `rdoc` value, and
   this work changes no contract. Tags fill the doc's fields, and the blocks hold
   the parsed text. `docs/adapters/ruby.md` explains the value.
8. **The corpus project: `sinatra`**, at commit
   `2e3f79139154b8bfdaad7ad516f35dcb0e70446a` (18 November 2026), licence MIT.
   One repository holds three gems that reopen the same modules, Minitest and
   RSpec, RDoc and YARD comments, and much dynamic code. Its routes sit in
   `examples/` and in tests.

## The trial run

The trial program parses each `.rb` file with the crate, walks the tree and
counts nodes. Machine: Apple silicon, 10 cores, 16 GB.

```sh
/usr/bin/time -l ./target/release/trial sinatra
```

| Project | Files | Size | Syntax errors | Time | Peak memory |
| --- | --- | --- | --- | --- | --- |
| `sinatra` | 147 | 0.7 MB, 24,259 lines | 0 | 0.01 s | 4.0 MB |
| `rake` `7cccb05` | 95 | 0.3 MB | 0 | under 0.01 s | 2.0 MB |
| `lobsters` `063b69d`, a Rails application | 540 | 1.0 MB | 0 | 0.02 s | 3.0 MB |
| `rspec` `16ab902` | 543 | 3.1 MB | 0 | 0.04 s | 3.9 MB |
| `puppet` `e227c27` | 2,155 | 13.0 MB | 2, on purpose | 0.17 s | 6.0 MB |
| `rails` `449e576` | 3,550 | 22.5 MB | 0 | 0.28 s | 9.8 MB |

In `sinatra` the program found 18,196 calls, 131 classes, 138 modules, 899
methods, 91 `super` calls and 2,866 comments. The first run took 0.13 s. A
release build takes 13 s, and the program holds 1.0 MB.

**Limits for `sinatra`:** the adapter finishes within **10 s** and **256 MB**
of peak memory, release build, in the `acu-toolchain` image. The parser uses a
small part of both. The adapter also holds every file's declarations at once.

## What the adapter reads

1. **Files:** `*.rb`, `*.rake`, `*.ru`, `*.thor`, `Rakefile`, `rakefile`,
   `Thorfile`, and each file without an extension in `exe/` or `bin/` whose
   first line names `ruby`. `include` and `exclude` of the request apply.
2. **Left out by default:** folders that start with a dot, `vendor`,
   `node_modules`, `tmp`, `log`, `coverage` and `pkg`.
3. **Metadata:** `*.gemspec` and `Gemfile` give names and dependencies. The
   adapter reads them as syntax. It maps no symbol of them.
4. **Test files** match the request's `tests` globs. By default: `test/` and
   `spec/` at the root of a project, and `*_test.rb` and `*_spec.rb` anywhere.
   `test_*.rb` alone does not count: `sinatra-contrib/lib/sinatra/test_helpers.rb`
   holds library code. Test files give the `tests` section only.
5. **Text that is not UTF-8:** the adapter reads the file and replaces each bad
   byte in docs and names. A note counts these files.
6. **Depth.** Prism refuses a file that nests too deeply (20,000 brackets in
   the trial), and accepts 5,000. The adapter walks the tree on a thread with a
   large stack, and a test covers 5,000.

### Projects, and which one sees which

1. A folder with a `.gemspec` holds a **gem**. A file belongs to the nearest
   gem folder above it. Files outside each gem belong to the root **project**,
   named after the root folder.
2. The gem's name comes from a literal: `Gem::Specification.new 'sinatra', …` or
   `s.name = 'sinatra-contrib'`. Otherwise the gemspec's file name gives it.
3. Project A **sees** project B when A's gemspec names B in `add_dependency`,
   `add_runtime_dependency` or `add_development_dependency`, when A's `Gemfile`
   holds `gem 'b', path: …`, or when A sees a project that sees B.

### One name in several projects

Ruby constants live in one global space, so two applications in one repository
can both declare `User`. A wrong merge gives wrong `exact` edges. So:

1. Every ID names the project of the declaration that owns the symbol.
2. Declarations of one constant make **one** symbol when their projects see one
   another, directly or through a project that also declares it. `Sinatra` in the
   three gems makes one symbol. Otherwise each group makes its own symbol.
3. A lookup for code of project A considers only declarations in projects that A
   sees, members included. `sinatra` does not see `sinatra-contrib`, so a call in
   `sinatra` never resolves to a method that `sinatra-contrib` adds.
4. Two declarations with two different resolved superclasses never load
   together in Ruby. Each makes its own symbol, and the second gains
   `@<file>:<line>`. A lookup prefers the one in its own file, then takes none
   and adds to a note.
5. A test file sees what its project sees.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| A gem | `rb:gem:<name>` | `module`, "gem" |
| The root without a gemspec | `rb:proj:<name>` | `module`, "project" |
| A folder: the unit | `rb:dir:<path>` | `directory`, "folder" |
| A file | `rb:file:<path>` | `file`, "file" |

1. Folders stay flat below their gem. Paths start at the root.
2. Two gems with one name: the second gains `@<path>`, in its container ID and
   in the project part of its symbols' IDs.
3. The gemspec's literal `summary` and `description` give the gem its doc. A
   comment at the top of a file gives the file its doc when a blank line follows
   it. Magic comments, `rubocop:` lines and a licence text do not count.

### Symbol IDs

`rb:<project>#<path>`. The path holds the full constant path. An instance
method follows `#`, and a singleton method follows a dot, as Ruby's own docs
write them. `atlas.yaml` can then name a symbol by the part after the first `#`.

| Case | ID |
| --- | --- |
| A class or module | `rb:sinatra#Sinatra::Base` |
| `def find` and `def self.find` in `Book` | `rb:lending#Book#find` and `rb:lending#Book.find` |
| A class that three files reopen | One ID, `rb:lending#Library`, with the members of all three |
| A constant, an instance method and a singleton method, all named `Limit` | `…#Library::Limit`, `…#Library#Limit`, `…#Library.Limit` |
| `def title=(text)` | `…#Book#title=` |
| `attr_accessor :title` | `…#Book#title`, one property |
| An operator, `def [](key)` | `…#Shelf#[]` |
| `initialize` | `…#Book#initialize` |
| `def helper` outside a class | `…#Object#helper`: Ruby puts it there |
| The body of a class, of a module, of a file | `…#Library.<class>`, `…#Rules.<module>`, `rb:lending#bin/lend.<main>` |
| A route block | `…#App.<GET /books/:id>`; in a classic file, `rb:lending#app.rb.<GET /books/:id>` |
| A method defined twice: `Sinatra::CommonLogger#call`, `base.rb` lines 258 and 264 | The second gains `@<file>:<line>` |

1. **Where a reopened class lives.** One file owns the symbol. The first rule
   that leaves one declaration decides: (a) the file's path matches the
   constant's name by [Zeitwerk's convention][zeitwerk]; (b) the declaration
   names a superclass; (c) it carries a doc comment; (d) its project comes first
   in dependency order; (e) its path comes first. Members keep their own
   locations, and the class as their parent.
2. In the 53 library files of `sinatra`, seven constants are reopened across
   files, and one pair of methods needs rule `@<file>:<line>`.
3. A top-level `def` in two files makes two symbols. A call takes the one of its
   own file first.

## Symbols

| Ruby | `kind`, `languageKind` | Notes |
| --- | --- | --- |
| `class` | `class`, "class" | also `Foo = Class.new(Base) do … end` |
| `Struct.new`, `Data.define` in a constant | `struct`, "struct" or "data class" | each literal member gives a property; the block gives methods. `class Point < Struct.new(:x)` also gets the members |
| `module` with instance methods, or one that something mixes in | `trait`, "module" | also `Module.new do … end` |
| `module`, any other | `namespace`, "module" | |
| `def` in a class or module | `method`, "method" | |
| `initialize` | `constructor`, "constructor" | |
| `def self.x`, `def Const.x`, `class << self`, `class << Const` | `method`, "singleton method" | modifier `static` |
| `define_method(:x)`, `define_singleton_method(:x)` with a literal name | as the `def` | the block or the method object gives the code |
| `alias`, `alias_method` with literal names | `method`, "alias" | one `calls` edge to the original |
| `def_delegator`, `def_delegators`, Rails `delegate … to:` with literals | `method`, "delegated method" | the edge follows the rules for calls |
| `attr_reader`, `attr_writer`, `attr_accessor`, `attr` with literals | `property`, "attribute" | modifier `readonly` for a reader alone |
| A constant | `constant`, "constant" | `value` cut to 80 characters. A constant that names a class counts as an alias of it |
| A top-level `def` | `function`, "top-level method" | |
| A body that calls a method of the map, or that registers an entry point | `function`, "class body", "module body" or "main program" | "Bodies and blocks" gives the reason |

1. **Names.** A class or module sits directly below its file, and its `name`
   holds the full path, `Sinatra::Base`. Nesting would hide every class of a gem
   inside one `module` box. A singleton method takes the name `self.find`: the
   viewer keys the members of an item by name.
2. **Where a declaration belongs.** The adapter tracks Ruby's `Module.nesting`.
   `class A::B` inside `module C` opens `C::A::B` when `C::A` exists, else `A::B`.
   `class ::A` starts at the top.
3. **Blocks.** A `def` inside a block belongs to the class around it, as in
   `helpers do … end`. Inside `Const.class_eval do` or `Const.class_exec do` it
   belongs to `Const`. `instance_eval` with a block on a constant makes singleton
   methods.
4. **Visibility.** `private`, `protected` and `public` work without arguments (up
   to the end of the body, `define_method` and `attr_*` included), with names,
   with a list, and before a `def` or `attr_*`. `private` does not change
   `def self.x`; `private_class_method` and `class << self` do.
   `private_constant` works on constants. `module_function` makes a
   public singleton method and a private instance method; the map shows the
   singleton one, and both forms of a call reach it.
5. **Exported** means public, without `:nodoc:`, `@private` or `@api private`. A
   member of a symbol that fails this test fails it too.
6. **Signature.** `text` holds the `def` line on one line. `params` keeps Ruby's
   marks: `*args`, `limit:`, `**options`, `&block`, `...`. Types come from the
   docs or a `sig`.

Public rules: [methods][ruby-methods], [classes and modules][ruby-modules] and
[`Module`][ruby-module].

### Bodies and blocks

1. **Bodies.** Ruby runs the body of a class. `class App < Sinatra::Base`
   calls `set` and `register` there. The schema lets only a function, method or
   constructor call something. So a body that calls a method of the map becomes a
   function symbol. In the 53 library files of `sinatra`, 298 calls sit in
   bodies, and 45 bodies call a method of the map. The body of a route file
   serves as the `registrar` of its entry points.
2. **Blocks.** Sinatra, Grape and Rake take the handler as a block. One body can
   hold 40 routes, and a trace from one route must not show the other 39. So an
   enabled plugin can turn a block into a symbol of kind `function`, with
   `languageKind` "route block" or "task block". The block's calls start there.
   Without the plugin they start at the body.
3. **The block owner hook.** A plugin gets each call that has a block, before the
   calls resolve. It answers with a name for the symbol and the type of `self`
   inside the block, or with nothing. The skeleton defines this interface.

## Docs

The adapter reads the comment lines directly above a declaration, without a
blank line between, as [YARD][yard-start] and RDoc do. A comment on a reopened
class: the owning file's comment wins, else the first one by path.

1. **YARD tags** ([list][yard-tags]): `@param`, `@option`, `@return`, `@raise`,
   `@example`, `@see`, `@deprecated`, `@since`, `@yield`, `@yieldparam`,
   `@yieldreturn`, `@overload`, `@note`, `@todo`, `@api`, `@private`,
   `@abstract`, `@author`, `@version`. The first seven and `@since` fill the
   doc's fields. Others, unknown ones included, keep their text in `tags`.
2. **YARD types:** `[String, nil]`, `[Array<Book>]`, `[Hash{Symbol => Book}]`.
   The type stands before or after the parameter's name.
3. **Directives:** `@!method name(args)`, `@!attribute [r] name`, `@!scope` and
   `@!visibility`. The first two make a symbol when the code declares none. Their
   own tags sit indented below them. `sinatra` holds 13 directives.
4. **RDoc** ([markup][rdoc]): `+code+`, `<tt>`, `*bold*`, `_emphasis_`, `=`
   headings, indented code, `*`, `-` and `1.` lists, `[term]` and `term::`
   labels, `:call-seq:`, `:nodoc:`, `:nodoc: all`, `:startdoc:`, `:stopdoc:`, and
   a part hidden between `#--` and `#++`. `=begin` blocks count as comments.
5. **Markdown:** back quotes, fences, `#` headings, links. The same text often
   mixes RDoc and Markdown, so the parser reads both.
6. **Links:** `{Book#find}`, `{Book.find the finder}`, and a code span that names
   exactly one symbol. Each resolves from the class of the comment.
7. **Places:** a class, module, method, singleton method, attribute, constant,
   `Struct` member, alias, top-level method, route block, task block (`desc` of
   Rake, Thor and Grape also gives a summary), gem and file.

In the six projects above, YARD types appear in `puppet` (2,943 lines),
`rspec` (504) and `sinatra` (32). Rails and Rake use RDoc.

## Edges

Every edge points from the user to the thing used. **`exact`** means: Ruby's
lookup rules, applied to names that the source states, leave one declaration.
**`heuristic`** means: the adapter matched a name, or followed a type that only a
comment states.

### How a receiver gets a type

1. `self`, written or implied: the class or module around the code. In a module,
   `self` can also hold any class that includes it.
2. A constant, by [Ruby's lookup][ruby-modules]: the lexical scopes, then the
   ancestors of the innermost one, then `Object`.
3. `Foo.new`, directly, in a local variable, or in an `@ivar`. All writes to the
   variable must agree. An `attr_reader` of such an `@ivar` passes the type on.
4. `self.class`, `self.class.new`, and `Foo.new.tap { }`, `.freeze`, `.dup`.
5. A literal: `"text"`, `[]`, `{}`, `:name`, `1`, `nil`. Its methods belong to
   Ruby's core and make no edge.
6. A Sorbet `sig` ([syntax][sorbet]). Its edges count as `exact`.
7. A YARD type. Its edges count as `heuristic`: no tool checks a comment.

### Calls

`from` names the method, body or block around the call.

| Construct | Edge | Other common forms | Confidence |
| --- | --- | --- | --- |
| A call on `self` | `calls`, to the method that the ancestors give | `find(1)`, `find 1`, `find`, `self.find`, `self.title = x`, `find?` | `exact` |
| A call on `self` that only subclasses or including classes define | `calls`, to each one, under the cap | a template method in a base class or a concern | `heuristic` |
| A call on a constant | `calls`, to the singleton method | `Foo.find`, `Foo::find`, `::Foo.find`, `Foo.()` for `self.call`, an inherited singleton method, one from `extend` | `exact` |
| `Foo.new` | `calls`, to `initialize`, inherited ones included | `new` and `self.class.new` inside the class, `Foo.new(…) do` | `exact` |
| A call on a typed receiver | `calls` | `a.b`, `a&.b`, a chain over several lines | as the type |
| `super` | `calls`, to the next ancestor's method | with and without arguments, in `initialize`, in a singleton method, in a `prepend`ed module | `exact` |
| An operator or an index on a typed receiver | `calls` | `a + b`, `a == b`, `a[i]`, `a[i] = x`, `-a`, `!a`, `a <=> b`, `a =~ b` | as the type |
| An assignment with an operator | `calls`, to the reader and the writer | `a.b ||= c`, `a.b += 1`, `a.b &&= c`, `a[i] ||= x`, `a.b, c = 1, 2` | as the type |
| A literal method name | `calls` | `send(:x)`, `public_send("x")`, `__send__(:x)`, `method(:x)`, `&:x`, `&method(:x)`, `instance_method(:x)` | as the receiver |
| `alias`, a delegated method | `calls`, to the original | `alias_method`, `def_delegators` | `exact` |
| A method reference in a class macro | `calls`, from the body | `before_action :load`, `validate :check`, `rescue_from E, with: :show`; only when the class has that method | `heuristic` |
| A call matched by its name alone | `calls`, to each candidate | an untyped local variable, parameter or `@ivar` | `heuristic` |

1. **Several definitions.** Two definitions of one name in one class make two
   `heuristic` edges. Grape declares `Grape::Json.dump` in two branches of an
   `if`, and neither ran in its tests.
2. **Overrides.** An edge points at the method that the static class gives. The
   viewer follows `overrides` to the code that can run.
3. **Ancestors outside the map** can define a method with the same name. A call
   on `self` that the map's own ancestors define still counts as `exact`.

### The fan-out cap (open question 2)

A name-matched call gets an edge to each candidate, when there are at most
**three**. With more it gets none, and a note counts it. Three filters run first:

1. A name that a core class of Ruby defines (`each`, `call`, `to_s`, `[]`: 721
   names) never matches by name. A script writes the list from Ruby 4.0.10 into
   a source file.
2. Private methods do not match a call with a receiver.
3. The argument count and the keywords must fit, and the caller's project must
   see the candidate.

A prototype resolved the calls of three projects. `TracePoint` recorded each
call while the projects ran their own tests, in a container with Ruby 4.0.10.
An edge counts as true when its call site called that target. Sites that no test
ran stay out.

| `sinatra` (53 files), cap | Sites with edges | Edges | Sites left out | True | False | Share true |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 53 | 47 | 47 | 32 | 16 | 67% |
| 2 | 74 | 78 | 26 | 38 | 45 | 46% |
| **3** | 89 | 114 | 11 | 50 | 73 | 41% |
| 5 | 92 | 127 | 8 | 51 | 79 | 39% |
| none | 100 | 177 | 0 | 55 | 109 | 34% |

"Edges" counts each pair of caller and target once; "True" and "False" count
each call site.

| Cap | Grape `a943436` (191 files): true, false | Thor `e0c1eff` (37 files): true, false |
| --- | --- | --- |
| 1 | 190, 18 | 92, 1 |
| 2 | 245, 108 | 124, 21 |
| **3** | 279, 175 | 132, 25 |
| 5 | 292, 240 | 137, 25 |
| none | 295, 289 | 137, 25 |

1. The step from two to three adds 54 true edges and 99 false ones over the
   three projects. The step from three to five adds 19 true and 71 false.
2. With cap 3, a true target exists for 49 of 81 name-matched sites that ran in
   `sinatra`, 271 of 332 in Grape and 125 of 131 in Thor.
3. Without filter 1, cap 1 adds 16 true and 190 false edges in `sinatra`, 23 and
   392 in Thor, and 9 and 232 in Grape. So the filter stays.
4. `exact` edges held for 585 of 604 sites in `sinatra`, 1,236 of 1,259 in Grape
   and 586 of 600 in Thor. Most others show a call that Ruby skipped on a line
   that ran, or an override in a subclass.
5. Calls that only a subclass or an including class defines held for 17 of 17,
   95 of 96 and 7 of 7 sites.
6. In `lobsters`, a Rails application, cap 3 covers 329 of 351 such sites.

### Types, mixins and folders

| Construct | Edge | Other common forms | Confidence |
| --- | --- | --- | --- |
| A superclass | `extends` | `class A < B::C`, `Class.new(B)`, `class A < Struct.new(…)` (to nothing, no note) | `exact` |
| A mixin | `extends`, to the module | `include A, B`, `prepend A`, `extend A`, `extend self` (none), `Foo.include(A)`, `Foo.send(:include, A)`, `include` in `class << self` | `exact` |
| A concern's hook | `extends`, from the class to `ClassMethods` | `base.extend(ClassMethods)` in `self.included`; `class_methods do` of [`ActiveSupport::Concern`][concern] | `heuristic` |
| A method that redefines an ancestor's | `overrides`, to the nearest one | an instance method, a singleton method, a method of a mixin, an attribute | `exact` |
| A type in a `sig` or a YARD tag | `param_type`, `return_type`, `field_type` | `[Array<Book>]`, `[Book, nil]`, `T.nilable(Book)` | `exact` for `sig`, `heuristic` for YARD |
| `Struct` members and attributes with a YARD type | `field_type` | `@return [Book]` above `attr_reader` | `heuristic` |
| A file that another one loads | `imports`, folder to folder | `require_relative 'a'`, `require 'sinatra/base'` through the `require_paths` of a visible gem, `load`, `autoload :A, 'a'` | `exact` |
| A constant that another folder declares | `imports`, folder to folder | a Rails application has no `require` lines | `exact` |

1. A `require` that names no file of the map goes to `externalImports`, by the
   first part of its path. Ruby's standard library stays out.
2. An ancestor outside the map makes no edge, and a note counts it. The symbol's
   text still shows its name.

### Constructs without an edge (open question 1)

A counted note covers each one:

| Construct | Counts in the library files of `sinatra` |
| --- | --- |
| A receiver of unknown type, with a name that core classes define | 1,231 |
| A name that more than three methods share | 11 |
| A call on `self` that nothing in the map defines (an ancestor outside, or `method_missing`) | 197 |
| `define_method` with a computed name, such as Sinatra's `set` | 5 |
| `send`, `__send__`, `public_send` with a computed name | 20 |
| `class_eval`, `instance_eval`, `instance_exec`, `eval` with a string or on a computed class | 11 |
| `const_get`, `const_set` | 2 |
| `def` on a value, `def app.call` | 3 |
| A computed mixin, superclass, attribute or visibility | 0 |

1. **`define_method`** with a literal name makes a method. With a computed name,
   also in a loop over a literal list, it makes none, and the note counts it.
2. **`method_missing`** shows as a method. The adapter does not guess which
   calls reach it.
3. **ActiveRecord associations.** `has_many :books`, `belongs_to`, `scope`,
   `enum` and a table's columns make no symbol and no edge. A note counts the
   macros. The corpus holds no ActiveRecord code, so no plugin follows. A later
   issue can add one.
4. **Concerns** work as mixins. The body of `included do` belongs to the concern
   itself.
5. `yield`, `block.call` and a call of a `Proc` name no method. A note counts
   them together.
6. A read or write of an attribute, an instance variable or a constant makes no
   edge: it runs no method of the map. The adapter uses them for types and tests.
7. No edge and no note: calls into Ruby's core, `Kernel` and constants outside
   the map; `is_a?(Foo)` and `rescue Foo`. The schema has no edge kind for the
   last two.

## Tests

Test files give the `tests` section. A test records each symbol that its code
uses: methods, constructors, attributes, and classes by constant.

| Framework | A test | Its name |
| --- | --- | --- |
| [RSpec][rspec] | `it`, `specify`, `example`, `scenario`, `its(:x)`, and the `x` and `f` forms, with a block, inside `describe`, `context`, `feature` or `RSpec.describe` | group names and the example's text, joined by ` > ` |
| [Minitest][minitest] | a public `test_*` method in a subclass of `Minitest::Test` | `BookTest > test_find` |
| [Minitest::Spec][minitest-spec] | `it`, `specify` inside `describe` | as RSpec |
| [Rails][rails-test] and contest style | `test "finds a book" do` in a class or a `describe` block | `BookTest > finds a book` |
| Test::Unit | a `test*` method in a subclass of `Test::Unit::TestCase` | as Minitest |

1. A superclass outside the map whose name ends in `TestCase`, `Test` or `Spec`
   counts as a test class. A project's own base class counts through its
   ancestors.
2. An example without a block waits for its code and adds no test. An `it` with
   a computed text keeps the source text of the argument.
3. **Shared code counts for each test that can run it:** `before`, `after`,
   `around`, `setup`, `teardown`; `let`, `let!` and `subject`; methods of the
   test class and its ancestors; methods in test files, at any depth; and
   [shared examples][rspec-shared] that `it_behaves_like`, `include_examples` or
   `include_context` names by a literal. The sub-gems of `sinatra` hold 18 such
   uses.
4. `described_class` and `subject` take the constant of the nearest `describe`.
   That constant alone does not count as a use by every example.
5. A file that matches the globs and declares no test adds none. A `test_*`
   method in a plain class adds none.
6. An inherited test counts once, for the class that declares it.

## Entry-point plugins

Common rules:

1. A path stays as the framework writes it: `/books/:id`. Rails'
   `(.:format)` and Grape's `(.json)` stay out of it.
2. A literal counts as a string, a symbol, `%w[]`, `%i[]`, or a constant of the
   map that holds one. `"#{PREFIX}/x"` resolves when each part does.
3. A part that the plugin cannot read adds to a counted note. The plugin leaves
   the entry out and never shows a shortened path.
4. A route inside a loop or a condition: a condition counts as true; a loop goes
   to the note, and so does `with_options`.
5. `handler` names a symbol. For a handler outside the map, `externalHandler`
   holds its text and `handler` names the registering body.
6. A call named `get` counts only where the framework's own class or file gives
   it that meaning. Each row below states that place.

### `rails`

Source: the [routing guide][rails-routing] and the [`Mapper`][rails-mapper] docs.
Place: `config/routes.rb`, `config/routes/*.rb`, and a block of
`<constant>.routes.draw` or `.routes.append`.

1. **Verbs:** `get`, `post`, `put`, `patch`, `delete`, `options`, `connect`,
   `match … via:`, `root`. Forms: `'x', to: 'c#a'`, `'x' => 'c#a'`, `'c/a'`,
   `:a` inside a controller scope, `controller:` with `action:`, several paths.
2. **Scopes:** `namespace`, `scope` (`path`, `module`, `controller`, and a path as
   the first argument), `controller`, `defaults`, `constraints`.
3. **Resources:** `resources` and `resource`, several names in one call, with
   `only`, `except`, `path`, `controller`, `module`, `param`, `path_names`,
   `shallow`, `shallow_path`; `member`, `collection`, `new`, `nested`,
   `on:`; `concern` and `concerns`; `draw(:admin)`.
4. **A probe with Rails 8.1.4.1** settles the cases that the guide leaves open:
   - `resource :profile` uses `profiles#show`.
   - `update` gives both `PATCH` and `PUT`.
   - A bare `get 'x'` inside `resources :articles` gives
     `/articles/:article_id/x`.
   - `shallow: true` keeps `/articles/:article_id/comments` for `index`, `new` and
     `create`, and gives `/comments/:id` for the rest.
   - `root` inside `namespace :admin` gives `/admin`.
   - `param: :slug` gives `/mail/:slug`, and `/mail/:msg_slug/notes` below it.
5. **Handler:** `admin/users#index` names `Admin::UsersController#index`, an
   inherited action included. An action without a method (Rails can render a
   template alone), `redirect(…)` and a mounted Rack application use
   `externalHandler`. A lambda uses `inline`.
6. `mount` gives one entry, with the mount path and no method. `direct` and
   `resolve` build URLs and give none.

### `sinatra`

Source: the [README][sinatra-intro], [`Sinatra::Namespace`][sinatra-namespace]
and [`Sinatra::MultiRoute`][sinatra-multi].

1. **Place, modular:** the body of a class whose ancestors reach `Sinatra::Base`
   or `Sinatra::Application`, also through the map's own classes, or the block of
   `Sinatra.new`. **Place, classic:** the top level of a file that requires
   `sinatra`, not `sinatra/base`.
2. **Verbs:** `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `link`,
   `unlink`, and `route :get, :post, '/x'`. Several paths give several entries.
   The `HEAD` route that `get` adds stays out.
3. **Patterns:** a string, `'/say/*/to/*'`, `'/x/?:id?'`, or a regular expression,
   which the path shows as written.
4. **Prefixes:** `namespace '/api' do`, nested ones included, and a verb without a
   path inside one. A namespace by pattern goes to the note.
5. **Mounts:** `run App` and `map '/x' do run App end` in `config.ru` or another
   `.ru` file ([Rack][rack-builder]), nested ones included. An application that
   two paths mount gives its routes twice. Without a mount, the routes keep their
   own paths.
6. **Handler:** the route block's own symbol. `get '/x', &:hi` and
   `&method(:hi)` name the method. `self` inside a block: an instance of the
   application, with its `helpers` modules.
7. Filters, `error` and `not_found` give no entry.

### `grape`

Source: the [README of Grape 4.3.1][grape-readme]. Place: the body of a class
whose ancestors reach `Grape::API` or `Grape::API::Instance`.

1. **Verbs:** `get`, `post`, `put`, `patch`, `delete`, `head`, `options`, `query`,
   and `route :any`, `route [:get, :post]`. No path means the scope's own path. A
   list of paths gives one entry each. `:any` shows as `ANY`.
2. **Scopes:** `namespace`, `group`, `resource`, `resources`, `segment`,
   `route_param :id`; `scope` adds no path.
3. **The order of a path**, by a probe: the mount path, then `prefix`, then the
   version, then the scopes, then the route: `/alt/api/v1/users/:id`.
4. **Versions:** `version 'v1', using: :path` (the default) adds a part, with one
   entry for each version in a list. `:header`, `:param` and
   `:accept_version_header` add none. A mounted class's own version replaces the
   outer one. `version 'v3' do` holds for its block. `version` and `prefix`
   apply to the routes and scopes that follow them, not to those above.
5. **Mounts:** `mount A`, `mount A => '/x'`, `mount({ A => '/x' }, with: …)`, and a
   mount inside a scope. A mounted class shows its routes below each mount only. A
   cycle of mounts stops, with a note. A mount of another Rack application gives
   one entry with `externalHandler`.
6. **Handler:** the route block's own symbol. `self` inside it: the endpoint, with
   the methods of `helpers do` and `helpers Mod`, those of the mounting class
   included. `desc` gives the block's summary.

### `rake`

Source: the [Rakefile format][rake-format] and the
[command line][rake-command]. Kind: `cli`. Place: `Rakefile`, `*.rake`, and a
class or file with `extend Rake::DSL` or `include Rake::DSL`.

1. `task :name`, `task name: [:a]`, `task "name" => "a"`, `task :name, [:arg] =>
   :a`, `multitask`, `Rake::Task.define_task`. The entry takes the name
   `rake db:migrate[version]`.
2. `namespace :db do`, nested ones included. `task "x:y"` inside it gives
   `db:x:y`. A namespace without a name goes to the note.
3. A task without a block runs its prerequisites. Its `handler` names the file's
   main program. A second definition of a task adds an entry only when it has a
   block.
4. A prerequisite gives a `heuristic` `calls` edge from one task block to the
   other, by Rake's name resolution: the own namespace first, then outwards.
5. `Rake::TestTask.new(:test)`, `RSpec::Core::RakeTask.new(:spec)` and other
   classes that end in `Task` with a literal name use `externalHandler`.
6. `file`, `directory` and `rule` name files. A note counts them.

### `thor`

Source: [the Thor site][thor-site], the [wiki][thor-wiki] and the
[`Thor`][thor-docs] docs. Kind: `cli`. Place: a class whose ancestors reach
`Thor`.

1. A command: a public method below a `desc` with a usage and a description. Thor
   1.5.0 refuses a method without one and prints a warning. Methods in
   `no_commands do` or `no_tasks do` stay out. `hide: true` keeps the command.
2. **Name:** the program, the subcommands, then the method's name:
   `lend shelf add`. A file in `exe/` or `bin/` that calls `App.start` gives the
   program's name. Without one, the name starts at the command.
3. `subcommand "shelf", Shelf` and `register(Shelf, "shelf", …)` nest, at any
   depth. A class below two parents shows its commands twice. A cycle stops.
4. `map "-v" => :version` and `map %w[-v --version] => :version` add an entry for
   each alias. `default_command` and `default_task` add one for the bare name.
5. Commands of a superclass in the map count for its subclass. `help` and `tree`
   of Thor itself stay out.
6. A `Thorfile` or `.thor` file gives `thor <namespace>:<command>`. The namespace
   comes from `namespace :x`, else from the class name in snake case.
7. `Thor::Group` runs all its methods in order. A note counts such classes.

## How the adapter avoids running the code

1. The adapter is a Rust program. It holds no Ruby interpreter and starts no
   other program, so no code of the mapped project can run, a planted `prism.rb`,
   `.rubyopt`, `.ruby-version` or `Gemfile` included.
2. It reads `.gemspec` and `Gemfile` as syntax. Ruby's own tools run both.
3. It follows no symbolic link that leaves the root, makes no network call and
   writes to standard output and standard error alone.
4. Prism's C code parses files that nobody checked. The exact pin and the
   `Cargo.lock` hash fix its version; Ruby runs the same code on each file.

## Notes

Each note counts and names up to three places: files that do not parse, files
with bytes that are not UTF-8, each row of "Constructs without an edge",
constants that projects without a link both declare, and each plugin's
unreadable entries. An unknown option and an unknown plugin stop the run.

## Fixtures

Each step owns `adapters/ruby/testdata/<step>/` and
`adapters/ruby/testdata/golden/<step>.json`. The steps: `skeleton`, `symbols`,
`docs`, `types`, `calls`, `tests`, `rails`, `sinatra`, `grape`, `rake`, `thor`.

1. Each folder tells one part of the invented lending library.
2. `request.json` in the folder holds the options and the plugins, so the harness
   finds a new step without a change to shared code.
3. `examples/lending-ruby/atlas.yaml` maps `adapters/ruby/testdata` without
   `golden/`, with all five plugins, and holds a count snapshot.
4. A plugin's fixture holds `routes.txt`: the framework's own table for the same
   files. The author prints it once, in a container with Ruby 4.0.10, and the
   pull request shows the command. The checks need no Ruby.

## Limits

1. Most calls in Ruby name no type. In the 53 library files of `sinatra`, 1,231
   of 3,253 calls have an unknown receiver and a name that core classes share.
   They make no edge.
2. Of the pairs of call line and target that ran in `sinatra`, the map shows 648
   of 957. `method_missing`, methods that `set` defines, and `send` with a
   computed name hide most of the rest. Grape reaches 1,669 of 2,099.
3. At cap 3, 41% of the name-matched edges were true in `sinatra`, 61% in Grape
   and 84% in Thor. The viewer draws `heuristic` edges in their own style.
4. Ruby can redefine any method at run time. `exact` describes the source.
5. Two scripts of one project that declare one class, such as `App` in two
   examples, merge when their superclasses agree.
6. A call to a gem outside the map makes no edge, and its class has no box.
7. ERB, Haml and Slim templates stay out, and so do calls inside them. `.rbs`
   and `.rbi` files and inline RBS comments (`#:`) stay out; a note counts the
   files.
8. Refinements count as plain modules: `refine String do` adds no method to
   `String`.
9. `tests` links no test to a route that it calls by path, `get '/books'`.
10. A plugin sees routes of its own framework alone. A Sinatra application that
    Rails mounts keeps its own paths.
11. Active Job, Sidekiq, Action Cable and Action Mailbox give no entry points.
12. A route block exists as a symbol only while its plugin runs. A tour that
    names it needs the plugin.
13. The viewer links a type only when its text holds one word, so
    `Lending::Book` shows without a link. `refs` still holds it.
14. A class whose owning declaration moves to another gem changes its ID.
15. A constant and an instance method of one name share a row in the viewer.

## Risks

1. **The crate moves.** Prism 2.0 renamed nodes. Keep every use of the crate's
   types in `parse.rs`, `declare.rs` and `calls.rs`, and let the golden files show
   a change.
2. **C code in the build.** A source build needs a C compiler. The Rust build on
   each supported system already needs a linker; `docs/install.md` must name the
   compiler too.
3. **Wrong `exact` edges** mislead more than missing ones. The sample of 30 edges
   in the calls step checks them, and "One name in several projects" has its own
   fixture.
4. **Licence.** The binary holds Prism's code. The archive needs its MIT text.
5. **The list of core names** comes from Ruby 4.0.10. A newer Ruby adds names.
   The script states its version at the top of the file that it writes.

## Corrections to the later issues

The issues came before this record. They name Ruby files; the adapter holds Rust.

**All of them.** Replace `adapters/ruby/lib/acu_adapter_ruby/<x>.rb` by
`adapters/ruby/src/<x>.rs`, and `adapters/ruby/test/<x>_test.rb` by
`adapters/ruby/tests/<x>.rs`. Plugins sit in `adapters/ruby/src/plugins/`, and
their tests in `adapters/ruby/tests/plugin_<name>.rs`.

1. **WP-52 (#160), skeleton.**
   - Remove `.github/workflows/adapter-ruby.yml` from the owned files, and the
     criterion on the `Dockerfile`, `pins` and workflow: decision 4.
   - Add `Cargo.toml`, `Cargo.lock`, `atlas.yaml` (a region for the adapter: the
     project's own map must stay complete) and `scripts/check.sh` (the safe folder
     `corpus/ruby/sinatra`).
   - Replace the criterion on a file that runs as code of the adapter: a test maps
     a project with a planted `prism.rb`, `.ruby-version` and a `Gemfile` that
     writes a file, and finds no such file afterwards.
   - Replace "the runtime or a library prints a warning": a test maps a file that
     does not parse, and standard output still holds the JSON alone.
   - Add: projects and which one sees which, the block owner hook with a stub, the
     5,000 brackets, and the limits of 10 s and 256 MB.
   - It fits one pull request without the image: the same parts of the Luau
     adapter hold about 1,000 lines, and its test harness 330.
2. **WP-53 (#161), symbols.** Split it:
   - 53a: constants, classes, modules, `Struct`, `Data`, aliases, the lookup of
     constants, ownership of reopened classes, and "One name in several projects".
     Fixture with three projects: two that both declare `User`, and one that a
     third one sees and reopens.
   - 53b: methods, visibility, attributes, `define_method`, `alias`, delegated
     methods, `module_function`, and each row of the ID table.
3. **WP-54 (#162), docs.** Add: RDoc markup, `:nodoc:` and its effect on
   `exported`, `:call-seq:`, `@overload`, `@option`, and the gem's and the file's
   doc. Replace "constructor parameters" by "`@param` of `initialize`": Ruby has
   no doc comment on a parameter.
4. **WP-55 (#163), types and calls.** Split it. Each part checks 30 random edges
   of `sinatra` and needs an L2 review:
   - 55a, fixture `types`: receivers, "Types, mixins and folders", and calls
     through `self`, constants, `new` and `super`.
   - 55b, fixture `calls`: the other rows of "Calls", the cap with its three
     filters, body symbols, the block owner hook, and every note.

   Correct the criterion on `define_method` and `send`: a literal name makes a
   symbol or an edge, and only a computed one adds to the note. Add to both: no
   edge of `sinatra` ends in `sinatra-contrib`, and no edge joins the two `User`
   classes.
5. **WP-56 (#164), tests.** Add: shared examples, `let`, `subject`, `setup`
   methods, `Minitest::Spec`, a computed example text, and
   `sinatra-contrib/lib/sinatra/test_helpers.rb` as library code.
6. **WP-57 (#165), `rails`.** Add: `concern`, `param`, `path_names`, `match`,
   `mount`, `redirect`, both verbs of `update`, actions without a method, and a run
   on `lobsters` from a scratch clone. It compares each entry with `routes.txt`.
7. **WP-58 (#166), `sinatra`.** Add: `namespace`, `route` of `MultiRoute`, several
   paths, `&:name` handlers, `Sinatra.new`, a file that requires `sinatra/base`
   alone as a name that only resembles the real one, and a run on
   `corpus/ruby/sinatra/examples`.
8. **WP-59 (#167), `grape`.** Add: the order of a path, lists of versions and
   paths, `using:`, a class that two paths mount, `helpers`, and a mount cycle.
9. **WP-60 (#168), `rake`.** Add: tasks without a block, a second definition,
   prerequisites, library tasks, `file` in the note, and a run on the three
   `Rakefile`s of `sinatra`.
10. **WP-61 (#169), `thor`.** Add: `no_commands`, a public method without `desc`,
    `hide`, `register`, a class below two parents, the program's name, and
    `Thor::Group` in the note.
11. **WP-62 (#170), proof.** Add `examples/lending-ruby/counts.json`. `sinatra`
    shows routes from `examples/` and tasks from its `Rakefile`s; the fixture shows
    the other three plugins. Each limit above goes into `docs/adapters/ruby.md`.
12. **WP-63 (#171), release.** The adapter needs no tool at run time.
    - Remove `cli/src/adapter.rs` and `scripts/check-pins.sh`: `acu` already finds
      a program beside itself. Keep `cli/src/doctor.rs` for one line beside
      `luau`.
    - Add `cli/src/cache.rs`, `cli/src/studio/setup.rs` and
      `cli/src/mcp/start.rs`, which name the adapters by hand.
    - Replace "checks the tools that the adapter needs" by "checks the program
      alone".
    - Add: the archive holds Prism's licence text, the container image holds the
      adapter, and `docs/install.md` names a C compiler for a source build.
    - Every platform can carry it, so drop the exception in the first criterion.

[crate]: https://docs.rs/ruby-prism/2.3.0/ruby_prism/
[zeitwerk]: https://github.com/fxn/zeitwerk
[ruby-methods]: https://docs.ruby-lang.org/en/4.0/syntax/methods_rdoc.html
[ruby-modules]: https://docs.ruby-lang.org/en/4.0/syntax/modules_and_classes_rdoc.html
[ruby-module]: https://docs.ruby-lang.org/en/4.0/Module.html
[yard-start]: https://rubydoc.info/gems/yard/file/docs/GettingStarted.md
[yard-tags]: https://rubydoc.info/gems/yard/file/docs/Tags.md
[rdoc]: https://ruby.github.io/rdoc/doc/markup_reference/rdoc_rdoc.html
[sorbet]: https://sorbet.org/docs/sigs
[concern]: https://api.rubyonrails.org/classes/ActiveSupport/Concern.html
[rspec]: https://rspec.info/features/3-13/rspec-core/example-groups/basic-structure/
[rspec-shared]: https://rspec.info/features/3-13/rspec-core/example-groups/shared-examples/
[minitest]: https://docs.seattlerb.org/minitest/
[minitest-spec]: https://docs.seattlerb.org/minitest/Minitest/Spec/DSL.html
[rails-test]: https://guides.rubyonrails.org/testing.html
[rails-routing]: https://guides.rubyonrails.org/routing.html
[rails-mapper]: https://api.rubyonrails.org/classes/ActionDispatch/Routing/Mapper/Resources.html
[sinatra-intro]: https://sinatrarb.com/intro.html
[sinatra-namespace]: https://sinatrarb.com/contrib/namespace
[sinatra-multi]: https://sinatrarb.com/contrib/multi_route
[rack-builder]: https://github.com/rack/rack/blob/main/lib/rack/builder.rb
[grape-readme]: https://github.com/ruby-grape/grape/blob/v4.3.1/README.md
[rake-format]: https://ruby.github.io/rake/doc/rakefile_rdoc.html
[rake-command]: https://ruby.github.io/rake/doc/command_line_usage_rdoc.html
[thor-site]: http://whatisthor.com/
[thor-wiki]: https://github.com/rails/thor/wiki
[thor-docs]: https://rubydoc.info/gems/thor/Thor
