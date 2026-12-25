# Plan: phase 6, the PHP adapter

This plan turns issue #26 (WP-17) into work. Read `AGENTS.md`,
`docs/schema.md`, `docs/adapters.md` and issue #26 first. It corrects the
issue's proposal where the proposal falls short, and answers its open
questions. CONTRIBUTING.md section 5 asks for this record before the code.
The work changed a few choices; "Changes during the work" at the end lists
them, and the sections above already hold the result.

## Decisions

1. **A PHP program on PHP 8.6.** The adapter, `adapters/php`, runs on PHP
   8.1 or later; its toolchain image pins PHP 8.6.0. It reads code with
   `nikic/PHP-Parser` 5.10.0, its one library. It never includes,
   autoloads or runs the code under analysis. Composer pins the library
   exactly: `composer.json` names `5.10.0`, and `composer.lock` holds its
   commit. The build step (`composer install`) fetches it once;
   a run downloads nothing.
2. **Its own resolver, not PHPStan, Psalm or BetterReflection.** The issue
   asks to compare them. The comparison, and the reasons:
   - PHPStan gives the best types, but it reflects classes through the
     project's autoloader and `vendor/`. Without `composer install`, which
     the adapter must not run, most of a framework project's types stay
     unknown. Its resolved call targets sit behind an internal API that
     has no promise of stability, and it ships as one large PHAR with its
     own release pace.
   - Psalm has the same need for `vendor/`, and adds about twenty
     Composer packages.
   - BetterReflection reads declarations without running code, but it
     answers questions about declarations only. It resolves no call inside
     a function body, so the adapter would still need a resolver for calls.
   - A resolver on top of PHP-Parser's `NameResolver` gets every class name
     right, because PHP resolves class names from `namespace` and `use`
     statements alone. It knows a value's type from a declared type, a
     PHPDoc tag (`@param`, `@return`, `@var`), `new`, `$this`, `self`,
     `static` and `parent`, and from Laravel's container helpers
     (`app(X::class)`). That covers most calls in typed code, the kind of
     code that benefits most from a map.
   The adapter's notes report the share of calls that resolved, so a reader
   can judge the map.
3. **PHP-Parser reads every input with its newest grammar.** Open
   question 2: the adapter needs PHP 8.1 or later to run, and reads code
   of any PHP version from 7.0 on, up to PHP 8.6. The newest grammar reads older code too, apart
   from syntax that PHP removed. For such code, the option `phpVersion`
   (such as `"7.4"`) picks an older grammar. A file that does not parse
   adds a note and stays out of the map.
4. **No change to the data format.** Every PHP word goes to `languageKind`.
   The kinds come from the schema's lists.
5. **PHPDoc takes the format `javadoc`.** The schema's list holds no
   `phpdoc`. PHPDoc grew out of Javadoc and keeps its tag syntax
   (`@param`, `@return`, `@see`, `{@link}`); the Java adapter takes the
   same format for both of its comment forms. `raw` keeps the comment as
   written. A new format name would change the contract.

## Corrections to the proposal

1. **Container kinds and units.** The proposal makes a namespace a unit
   and also names folders. The two overlap: PSR-4 maps each namespace to
   one folder. So a namespace makes the unit, and a folder makes a unit
   only for files in the global namespace, such as Laravel's `routes/`
   and `config/` and a WordPress plugin. Each namespace and each such
   folder sits flat under the Composer package, as Go packages sit under
   their module.
2. **Edge names.** The schema names the type edges `field_type`,
   `param_type` and `return_type`, not `field`, `param` and `result`.
3. **Trait use.** The proposal asks for `extends` with a note, or a new
   kind. An edge has no note field, and a new kind changes the contract.
   So `use SomeTrait;` in a class makes an `extends` edge from the class to
   the trait. The trait's own `languageKind`, "trait", tells the reader.
   A method that a class inherits from a trait counts as the class's own
   for calls: `$this->tick()` points at the trait's method.
4. **Property IDs.** PHP lets a class hold a property `$name` and a
   method `name()` at once; Laravel models do this often. A property's
   path keeps the `$`: `php:Lending\Domain#Book.$title`. Methods and
   constants keep their plain names.
5. **`@method` and `@property` members.** They become members with the
   modifier `magic` and the `languageKind` "magic method" or "magic
   property", as the proposal asks. A call that only such a member
   explains counts as `heuristic`: the code that runs sits in `__call`.
6. **Facades and the container (open question 1).** Laravel's own
   facades (`Route`, `Auth`, `DB`) live in `vendor/`, so they lead off the
   map in any case. The adapter follows one level of indirection that the
   project's own code states:
   - A facade of the project, a class that extends `Facade` and whose
     `getFacadeAccessor()` returns `X::class`, sends a static call
     `Facade::m()` to `X::m`, as `heuristic`.
   - `app(X::class)`, `resolve(X::class)`, `app()->make(X::class)` and
     `App::make(X::class)` give a value of type `X`. A call through it
     points at `X`'s method, as through any typed value.
   - A binding of an interface to a class (`$this->app->bind(I::class,
     C::class)`) stays unfollowed. A call through `I` points at `I`'s
     method, as every call through an interface does.
   - A facade or helper keyed by a string (`app('cache')`) resolves to
     nothing.
7. **Calls on untyped values.** The proposal allows a heuristic edge or
   none. The Python adapter guesses from a unique method name, but a
   Laravel project calls hundreds of Eloquent methods (`save`, `where`,
   `update`) through untyped values; a project method of the same name
   would collect false edges. So a call on a value of unknown type makes
   no edge, and the notes count such calls.
8. **Entry-point plugins.** The proposal names Laravel and Symfony routes
   and WordPress hooks. Each framework's console commands come along at
   little cost: Laravel commands with a `$signature`, Symfony commands
   with `#[AsCommand]`. A WordPress hook takes the entry kind `message`.

## What the adapter reads

1. Every `.php` file under the root that `include` and `exclude` allow. It
   skips folders whose name starts with a dot, `vendor`, `node_modules`,
   `storage` and `bootstrap/cache`, and Blade templates (`*.blade.php`).
2. **The Composer package** comes from `name` in the root's
   `composer.json`, else the root folder's name. The adapter reads one
   package per root.
3. **PSR-4.** The `autoload` and `autoload-dev` sections of `composer.json`
   name the project's namespace prefixes. A class name under such a prefix
   that the adapter cannot find counts as missing; any other unknown name
   counts as outside code.
4. **Test files** match the request's `tests` globs, by default
   `tests/**`, `**/tests/**` and `**/*Test.php`. The adapter reads them for
   the tests, but never maps them.

## Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The Composer package | `php:pkg:<name>` | `package`, "Composer package" |
| A namespace: the unit | `php:ns:<namespace>` | `namespace`, "namespace" |
| A folder of global-namespace files: the unit | `php:dir:<path>` | `directory`, "folder" |
| A file | `php:file:<path>` | `file`, "file" |

1. A namespace takes its full name as its name: `Lending\Store`. Its
   `path` names the deepest folder that holds all its files, so region
   patterns in `atlas.yaml` can name folders.
2. A symbol ID joins the namespace and the symbol's path:
   `php:Lending\Store#MemoryStore.find`. A symbol of the global namespace
   takes an empty namespace: `php:#lending_boot`.
3. A file with two `namespace` blocks puts its file under the first. Its
   symbols keep their own namespaces in their IDs.
4. A second declaration of one name gains `@<file>:<line>`; the first keeps
   the plain ID. PHP names of classes and functions ignore case, so the
   resolver compares them in lower case; IDs keep the case as declared.

## Symbols

| PHP | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class", or "abstract class" |
| `interface` | `interface` | "interface" |
| `trait` | `trait` | "trait" |
| `enum` | `enum` | "enum", or "backed enum" |
| An enum `case` | `constant`, member | "enum case" |
| `function` | `function` | "function" |
| A method | `method`, member | "method", "static method" or "abstract method" |
| `__construct` | `constructor`, member | "constructor" |
| A property | `property`, member | "property", "static property" or "promoted property" |
| A class constant | `constant`, member | "class constant" |
| `const X = …` or `define('X', …)` | `constant` | "constant" |
| `@method` | `method`, member | "magic method" |
| `@property`, `@property-read`, `@property-write` | `property`, member | "magic property" |

1. An anonymous class and a closure make no symbol. The calls inside a
   closure count for the function around it.
2. `exported`: a top-level symbol always; a member when it holds `public`
   (or no visibility word) and its class counts as exported.
3. Modifiers name `public`, `protected`, `private`, `static`, `abstract`,
   `final`, `readonly` and `magic`.
4. Attributes go to `annotations`, as written: `#[Route('/books')]`.
   `satisfies` lists the parent class, the interfaces and the traits of a
   class-like that sit outside the map, by fully qualified name, sorted:
   `Illuminate\Database\Eloquent\Model`, `Stringable`.
5. A signature leaves out nothing: each parameter keeps its `$`, its type
   (the declared type, else the `@param` type), `optional` and `default`
   from a default value, and `rest` from `...`. `results` holds the
   declared return type, else the `@return` type. `text` shows the
   declaration as written up to the body.
6. A property's `type` comes from its declared type, else from `@var`. A
   promoted constructor parameter makes a property too.
7. A constant's `value` holds its source text, cut to 80 characters.

## Docs

1. The adapter reads the `/** … */` comment before each declaration, and
   the file's own doc comment: the doc comment before the file's first
   statement, or before the statement after `declare(strict_types=1);`,
   unless that statement declares a symbol. Other comments stay out.
2. The body text holds Markdown, as PHPDoc allows: paragraphs, bullet and
   numbered lists, fenced code blocks and `<code>` blocks. A summary ends
   at the first full stop that ends a line or that a space follows, or at
   the first blank line.
3. Tags: `@param` fills `params`, `@return` fills `returns`, `@throws`
   fills `throws`, `@deprecated` fills `deprecated`, `@since` fills
   `since`, `@see` fills `seeAlso`, `@example` fills `examples`, and
   `@template` fills `typeParams`. `@var`, `@property` and `@method` shape
   symbols. Other tags go to `tags`.
4. Inline tags: `{@link https://…}` and `{@link https://… label}` become a
   web link. `{@see X}` and `{@link X}` with a class, function or method
   name (`Library::borrow()`) resolve through the file's `use` statements
   to a `sym:` link; a name that resolves to nothing keeps its text as
   code. Backticks stay code.

## Edges

1. `calls`: each call inside a function or method, closures included:
   function calls, method calls (`->` and `?->`), static calls (`::`),
   and `new`. A call of `new X` points at `X`'s constructor, found through
   the parent classes, and makes no edge when none exists on the map. A
   call is `exact` when the resolver knows the receiver's type and finds
   the method on it or its ancestors.
2. The resolver tracks types inside one function, without regard to the
   order of statements. A variable that receives values of two types has
   no type. It knows types from:
   - declared parameter, property and return types, and `@param`, `@var`
     and `@return` tags, with `?X` and `X|null` read as `X`;
   - `$x = new X`, `$x = f()` with a known return type, `/** @var X $x */`,
     and `foreach ($xs as $x)` where `$xs` has the type `X[]`,
     `array<X>`, `list<X>`, `iterable<X>` or `Collection<int, X>`;
   - `$this`, `self`, `static` and `parent`; a return type of `static`,
     `self` or `$this` takes the receiver's class.
3. `extends`: a class to its parent, an interface to the interfaces it
   extends, and a class or trait to each trait it uses (correction 3).
4. `implements`: a class or enum to each interface it names.
5. `overrides`: a method to the method of the same name in the nearest
   ancestor: the parent classes with their traits first, then the
   interfaces.
6. `field_type`, `param_type`, `return_type`: from declared types and the
   PHPDoc tags, to each class, interface, trait or enum of the project
   that the type names, generics included (`Collection<int, Book>` names
   `Book`).
7. `imports`: a unit to each other unit whose symbols its `use`
   statements name.
8. Names outside the project go to the unit's `externalImports` by their
   first namespace segment (`Illuminate`), with a note that counts them.
   PHP's own classes and functions stay out, and so does every name
   without a namespace, such as Laravel's global helper `dispatch`: it
   names no package.
9. A note counts the call sites: those that reached the map, those that
   reached code outside the project, and those on values of unknown type.
   A call to a member that a class of the map lacks counts as outside when
   the class extends, uses or implements something outside the map;
   otherwise, as on a trait's `$this`, it counts as unknown.

## Tests

1. PHPUnit: in a test file, each method of a class whose name starts with
   `test`, or that carries `@test` or `#[Test]`. Its name follows
   PHPUnit: `Tests\Unit\LibraryTest::test_borrow`.
2. Pest: each call of `it(…)` and `test(…)` at the top of a test file or
   inside `describe(…)`. Its name joins the file, the `describe` texts and
   the description: `tests/Feature/RoutesTest.php::books › it lists
   books`; `it` adds "it " as Pest does.
3. Each project name that a test's body uses (a call, `X::class`, `new X`,
   a static call, a type) records the test against that symbol.

## Entry-point plugins

Each plugin reads the syntax tree. A receiver counts only through its
resolved name, so a project's own `Route` class never counts.

1. `laravel`:
   - `Route::get`, `post`, `put`, `patch`, `delete`, `options`, `any` and
     `match` (`Illuminate\Support\Facades\Route`, or the global alias
     `Route`). The action `[X::class, 'm']` serves with `X::m`, the action
     `X::class` with `X::__invoke`, and `'X@m'` with `X::m`. A closure
     serves inline: the handler names the function around it, or the route
     stays out at file level, and a note counts it.
   - `Route::resource` and `Route::apiResource` add the seven (or five)
     actions that Laravel defines, narrowed by `->only()` and
     `->except()`. `update` answers both `PUT` and `PATCH`, as in Laravel.
   - Groups: `Route::prefix('x')->…->group(fn)`,
     `Route::group(['prefix' => 'x'], fn)`, and
     `Route::controller(X::class)->group(fn)`, whose routes name a method
     as a string.
   - `routes/api.php` takes the prefix `/api`, as Laravel's default
     routing does.
   - Commands: a class with a `$signature` property that extends a
     `Command` class serves `artisan <name>` with its `handle` method.
2. `symfony`:
   - `#[Route]` attributes (`Symfony\Component\Routing\Attribute\Route`
     and `…\Annotation\Route`) on controller methods, with the class's
     `#[Route]` as a prefix, and `methods:`.
   - YAML files `config/routes.yaml` and `config/routes/*.yaml` with
     `path`, `controller: X::m` and `methods`. A small reader of its own
     reads the maps and lists that route files use.
   - Commands: `#[AsCommand(name: 'x')]` serves `x` with `__invoke` or
     `execute`.
3. `wordpress`: `add_action('hook', $callback)` and `add_filter`, as entry
   kind `message`, named `action <hook>` or `filter <hook>`. The callback
   may name a function (`'f'`), a method (`[$this, 'm']`,
   `[X::class, 'm']`, `'X::m'`), or a closure, which serves inline.

## Fixture and tests

1. `adapters/php/testdata/fixture`: an invented lending library, as the
   other fixtures. A Composer package `acme/lending` with the namespaces
   `Lending`, `Lending\Domain`, `Lending\Store` (an interface, a trait and
   a store in memory), `Lending\Http\Controllers` (Laravel),
   `Lending\Symfony` (Symfony), `Lending\Console`, and global files:
   Laravel's `routes/`, Symfony's `config/routes.yaml`, and a WordPress
   plugin in `wordpress/`. `tests/` holds PHPUnit and Pest tests. One file
   does not parse. The fixture never runs; it installs no framework.
2. A golden file `testdata/golden/fixture.json`, rewritten with
   `UPDATE_GOLDEN=1 php adapters/php/tests/run.php`.
3. Schema validation, with a small validator in the tests for the keywords
   that `schema/atlas.schema.json` uses, so the tests need no package.
4. Named facts that read as sentences, and unit tests for the PHPDoc
   parser and the YAML reader. The tests run with a small runner of their
   own, so they need no PHPUnit.
5. `php -l` checks that every file of the adapter parses. The adapter
   adds no formatter, which would be a second dependency; its code follows
   PSR-12 by hand, with four-space indents (`adapters/php/.editorconfig`).

## Corpus

1. `laravelio/laravel.io` at commit `1766bc2` (11 December 2026), as
   `corpus/php/laravel.io`. It runs on Laravel 13 and PHP 8.5, routes
   through `routes/web.php` and `routes/api.php`, has artisan commands,
   and tests with Pest. Its `vendor/` stays absent.
2. `examples/laravelio/atlas.yaml` maps `app/`, `routes/`,
   `database/factories/` and the global helpers in
   `resources/helpers.php`, with regions and a tour. It also reads
   `tests/`, for the tests only. Its counts sit in
   `examples/laravelio/counts.json`.
3. `examples/lending-php/atlas.yaml` maps the fixture, so `acu` runs every
   plugin.

## Build and pins (open question 3)

1. `adapters/php/Dockerfile` builds the toolchain image from
   `php:8.6.0-cli-bookworm`, by digest. PHP-Parser needs the extensions
   `tokenizer` and `json`, which the official image holds; it needs no
   other. The image lacks `mbstring`, so the adapter uses none of its
   functions. Composer comes from `composer:2.11.2`, by digest. The image also
   builds `acu` with the Rust image of the root `Dockerfile`, and copies
   Node from the root's Node image, for the count check.
2. `adapters/php/pins` keeps four groups in step: the PHP version (the
   image and `config.platform.php` in `composer.json`), PHP-Parser
   (`composer.json` and `composer.lock`), and the Rust and Node images
   (the adapter's `Dockerfile` and the root `Dockerfile`).
3. Inside this repository, `acu` runs `php adapters/php/bin/acu-adapter-php`
   once `adapters/php/vendor/autoload.php` exists; else it names the build
   command, `composer install --working-dir=adapters/php`.
4. `acu-adapter.json` names the plugins `laravel`, `symfony` and
   `wordpress`.
5. The release archives, the root `Dockerfile` and `ci.yml` stay out of
   this change; a later issue adds the adapter there.

## Limits

The output's notes list these limits, and the help text repeats them:

1. Calls on values whose type the adapter cannot tell do not appear: an
   untyped parameter, a value from outside code, `$x->$name()`,
   `new $class`, variable functions and `call_user_func`.
2. A call through an interface or an abstract method points at that
   method; the viewer follows `implements` and `overrides`.
3. `__call`, `__callStatic` and `__get` hide what code runs. A call that
   only a `@method` tag explains counts as heuristic.
4. Laravel facades, container bindings and Eloquent's magic are followed
   only as correction 6 says.
5. Code at file level, outside functions, makes no calls on the map, and
   a route closure at file level has no handler.
6. Classes from `vendor/` stay off the map; the adapter installs nothing,
   so their methods' return types count as unknown.
7. The resolver ignores the order of statements, and `instanceof` checks
   do not narrow a type.
8. Blade templates, anonymous classes and conditional declarations
   (`if (!function_exists(…))`) count as written: templates stay out, an
   anonymous class makes no symbol, and a conditional function counts
   once.

## Risks

1. Laravel code leans on facades, helpers and Eloquent's magic, so many of
   its calls go to `vendor/` or stay unknown. The notes report the share,
   so a reader sees the gap.
2. A plugin may miss an unusual registration, such as a route added in a
   loop or in a service provider. The limits in `docs/adapters/php.md`
   say so.

## Changes during the work

1. PHP 8.6.0 (19 November 2026) and PHP-Parser 5.10.0 (28 November 2026)
   replaced PHP 8.5.13 and PHP-Parser 5.9.0; both had passed two weeks.
2. The doc format changed from `jsdoc` to `javadoc`, which issue #73 added
   to the schema after the first draft of this record.
3. `satisfies`, the file doc after `declare`, the split between outside
   and unknown calls (Edges, item 9), and the rule for names without a
   namespace came in while mapping Laravel.io.
4. The reviews of the pull request changed how the resolver works: it
   types the variables of a function in rounds until no type changes, it
   follows the trait rules `insteadof` and `as`, and it knows the classes of
   the test files, which stay off the map.
5. The laravel plugin reads in two passes. The first finds the route files
   that a group loads, so that the second reads each of them under its
   group.
