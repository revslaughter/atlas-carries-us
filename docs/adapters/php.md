# The PHP adapter

This file holds the decisions and the limits of the PHP adapter,
`adapters/php`. [`../adapters.md`](../adapters.md) holds what every adapter
shares: the protocol, the tests, and how to ship an adapter.
[`../plans/phase-6-php.md`](../plans/phase-6-php.md) records the design and
the reasons behind it.

## PHP (done)

The PHP adapter, `adapters/php`, runs on PHP 8.1 or later; its toolchain
image pins PHP 8.6.0. It reads code with `nikic/PHP-Parser` 5.10.0, its one
library, which Composer installs from `adapters/php/composer.lock`. It never
includes, autoloads or runs the code under analysis, and it runs no
`composer install` in the project. A resolver of its own follows PHP's rules
for names and knows a value's class from a declared type, a PHPDoc tag,
`new`, `$this`, `self`, `static`, `parent` and Laravel's `app(X::class)`.
PHPStan and Psalm need the project's `vendor/` folder to give types, and
BetterReflection resolves no call; the design record compares them. On
Laravel.io the counts sit in `examples/laravelio/counts.json`.

Inside this repository, run `composer install --working-dir=adapters/php`
once; then `acu` runs `php adapters/php/bin/acu-adapter-php`.
`adapters/php/check.sh` runs the adapter's checks in its toolchain image
(`adapters/php/Dockerfile`); `php adapters/php/tests/run.php` runs its tests
alone, and `UPDATE_GOLDEN=1 php adapters/php/tests/run.php` rewrites the
golden file.

### What it reads

1. Every `.php` file under the root that `include` and `exclude` allow. It
   skips folders whose names start with a dot, `vendor`, `node_modules`,
   `storage` and `bootstrap/cache`, and Blade templates (`*.blade.php`).
2. The Composer package's name comes from `name` in the root's
   `composer.json`, else from the root folder's name. Its PSR-4 rules
   (`autoload` and `autoload-dev`) name the project's own namespaces.
3. Test files match the request's `tests` globs, by default `tests/**`,
   `**/tests/**` and `**/*Test.php`. The adapter reads them for the tests,
   but never maps them.
4. The parser reads PHP 7.0 to 8.6 with its newest grammar. The option
   `phpVersion`, such as `"7.4"`, picks an older grammar for code that uses
   syntax that PHP has since removed. It takes a string from `"7.0"` to
   `"8.6"`; any other value stops the run with a message.
5. A file that does not parse stays out, and so does one whose `use`
   statements clash, such as two for one name, or one that the adapter
   cannot read, such as a broken link. A note names each with the reason.
6. The program lifts PHP's memory limit, because a large project needs more
   than the default of 128 MB, and sends PHP's own messages to standard
   error.

### Containers and IDs

| Container | ID | `kind`, `languageKind` |
| --- | --- | --- |
| The Composer package | `php:pkg:<name>` | `package`, "Composer package" |
| A namespace: the unit | `php:ns:<namespace>` | `namespace`, "namespace" |
| A folder of files in the global namespace: the unit | `php:dir:<path>` | `directory`, "folder" |
| A file | `php:file:<path>` | `file`, "file" |

1. Units stay flat under the package. A namespace's `path` names the
   deepest folder that holds all its files, so region paths in `atlas.yaml`
   name folders.
2. A file with two `namespace` blocks joins the unit of the first.
3. A symbol ID joins the namespace and the symbol's path:
   `php:Lending\Store#MemoryStore.find`. The global namespace stays empty:
   `php:#lending_slug`. A property keeps its `$`
   (`php:Lending\Domain#Book.$title`), because PHP lets a class hold a
   property and a method of one name.
4. A second declaration of one name gains `@<file>:<line>`. The resolver
   compares class, function and method names in lower case, as PHP does;
   IDs keep the case as declared.

### Symbols

| PHP | `kind` | `languageKind` |
| --- | --- | --- |
| `class` | `class` | "class", or "abstract class" |
| `interface` | `interface` | "interface" |
| `trait` | `trait` | "trait" |
| `enum` | `enum` | "enum", or "backed enum" |
| An enum `case` | `constant` | "enum case" |
| `function` | `function` | "function" |
| A method | `method` | "method", "static method" or "abstract method" |
| `__construct` | `constructor` | "constructor" |
| A property | `property` | "property", "static property" or "promoted property" |
| A class constant | `constant` | "class constant" |
| `const X = …`, or `define('X', …)` | `constant` | "constant" |
| A `@method` tag | `method` | "magic method" |
| A `@property`, `@property-read` or `@property-write` tag | `property` | "magic property" |

1. An anonymous class and a closure make no symbol; the calls inside a
   closure count for the function around it.
2. `exported`: every top-level symbol; a member when it holds `public` (or
   no visibility word) and its class counts as exported.
3. Modifiers name `public`, `protected`, `private`, `static`, `abstract`,
   `final`, `readonly`, `magic`, and `read-only` or `write-only` for a
   magic property.
4. Attributes go to `annotations`, as written. `satisfies` lists a
   class-like's parent, interfaces and traits outside the map, by fully
   qualified name.
5. A signature keeps each parameter's `$`, its declared type (else its
   `@param` type), `default`, `optional` and `rest`. `results` holds the
   declared return type, else the `@return` type. `text` holds the
   declaration up to its body.
6. A property's `type` comes from its declared type, else from `@var`. A
   promoted constructor parameter makes a property too. A constant's
   `value` holds its source text, cut to 80 characters.
7. `@template` fills `typeParams`, such as `<T>`.

### Docs

1. The adapter reads the `/** … */` comment before each declaration, and a
   file's own doc comment: the one before its first statement, or before
   the statement after `declare(strict_types=1);`, unless that statement
   declares a symbol. A promoted parameter documents its property with its
   own comment, `@var` included, and the constructor's `@param` fills what
   that comment lacks.
2. PHPDoc takes the format `javadoc`: PHPDoc grew out of Javadoc and keeps
   its tags. The schema has no `phpdoc`.
3. The body holds Markdown: paragraphs, lists, headings, quotes, fenced
   code and `<code>` blocks. The summary ends at the first full stop that
   a space or the end of the line follows, or at the first blank line.
4. `@param`, `@return`, `@throws`, `@deprecated`, `@since`, `@see`,
   `@link`, `@example` and `@template` fill their fields. `@var`,
   `@property` and `@method` shape symbols, and `@phpstan-*`, `@psalm-*`
   and `@phan-*` tags stay out. Other tags go to `tags`.
5. `{@see X}` and `{@link X}` resolve through the file's `use` statements:
   a class, a function, `X::method()`, `X::$property` or `X::CONSTANT` on
   the map becomes a `sym:` link; a web address becomes a link; anything
   else stays code.

### Edges

1. `calls`: function calls, method calls (`->` and `?->`), static calls
   and `new`, inside functions and methods, closures included. `new X`
   points at `X`'s constructor, found through its parents. A call counts
   as `exact` when the resolver knows the receiver's class and finds the
   member on it, its traits, its parents or its interfaces. The rules
   `insteadof` and `as` of a trait `use` pick the trait's method.
2. The resolver types a variable from each value that the function gives
   it, without regard to the order of statements, and only when all of
   them agree: a declared or `@param` type, `new X`, a call with a known
   return type, `@var`, a typed `catch`, and `foreach` over a typed list
   (`X[]`, `list<X>`, `array<K, X>`, `iterable<X>`, `Collection<K, X>`, and
   `Generator<K, X, S, R>`, whose values come second). A value that depends
   on the variable itself, as in `$q = $q->where()`, counts with the type
   that the other values give. A property without a type takes the class that every assignment of
   `$this->x` in its class gives it. A return type of `static` or `$this`
   takes the receiver's class, and a call through `parent::` or `self::`
   keeps the class of the code around it.
3. A call that only a `@method` tag explains counts as `heuristic`, and
   so does a static call on a facade of the project: a class whose
   `getFacadeAccessor()` returns `X::class` sends `Facade::m()` to `X::m`.
   `app(X::class)`, `resolve(X::class)`, `app()->make(X::class)`,
   `$this->app->make(X::class)` and `App::make(X::class)` give a value of
   class `X`.
4. A function call inside a namespace tries the namespaced function first,
   then the global one, as PHP does.
5. `extends`: a class to its parent, an interface to the interfaces it
   extends, and a class or trait to each trait it uses. The trait's
   `languageKind`, "trait", tells a reader which is which.
6. `implements`: a class or enum to each interface it names.
7. `overrides`: a method to the method of the same name in the nearest
   ancestor: its traits and parents first, then its interfaces. A private
   method of a parent class does not count, because PHP does not override
   it.
8. `field_type`, `param_type`, `return_type`: from declared types and
   PHPDoc tags, to each class-like of the map that the type names,
   generics, arrays and shapes included. In a declared type, `Resource` or
   `Number` always names a class. In PHPDoc, such a word names the class
   that a `use` statement or the namespace on the map gives, else the
   pseudo-type; in lower case, `resource` names the pseudo-type.
9. `imports`: a unit to each other unit whose symbols its `use`
   statements name. Outside names go to `externalImports` by their first
   namespace segment, such as `Illuminate`. PHP's own names, and names
   without a namespace, stay out.
10. A note counts the call sites that reached the map, those that reached
    code outside the project, and those on values of unknown type.

### Tests

1. PHPUnit: in a test file, each public method of a class whose name starts
   with `test`, or that carries `@test` or `#[Test]`. Its name follows
   PHPUnit: `Lending\Tests\Unit\LibraryTest::test_shelf_lists_titles`.
2. Pest: each `it(…)` and `test(…)` at the top of a test file or inside
   `describe(…)`, with any chain such as `->with(…)`. Its name joins the
   file, the `describe` texts and the description, and `it` adds "it ":
   `tests/Feature/RoutesTest.php::loans › it counts no overdue loans at
   first`.
3. Each symbol of the map that a test's body uses (a call, `new X`,
   `X::class`, a constant, a static call, a parameter type) records the
   test against that symbol. `$this` has the type of the test class, so a
   call through a property or a helper method of the class counts. The
   classes of the test files type these calls, and stay off the map.

### Entry-point plugins

Each plugin reads the syntax tree. A receiver counts through its resolved
name, so a project class that happens to carry the name `Route` never
counts.

1. `laravel`:
   - `Route::get`, `post`, `put`, `patch`, `delete`, `options`, `any` and
     `match`, on `Illuminate\Support\Facades\Route` or the global alias
     `Route`. The action `[X::class, 'm']` serves with `X::m`, the action
     `X::class` with `X::__invoke`, and `'X@m'` with `X::m`. A closure
     inside a function serves inline in it.
   - `Route::resource` and `Route::apiResource` add the seven (or five)
     actions that Laravel defines. `Route::singleton` and
     `Route::apiSingleton` add the actions of a single resource, with
     `creatable` and `destroyable`. The plural forms, such as
     `Route::resources([...])`, add one such set for each entry. `only()`
     and `except()`, or `only` and `except` in the options array, narrow
     the actions; `update` answers both `PUT` and `PATCH`. In a name such as
     `admin/photos`, `admin` is a prefix, and the parameter takes its name
     from `photos`: a few English rules give the singular. `shallow()`,
     `parameters()` and `parameter()`, or the options `shallow` and
     `parameters`, shape the path as in Laravel.
   - Groups: `Route::prefix('x')->…->group(…)`,
     `Route::group(['prefix' => 'x'], …)` and
     `Route::controller(X::class)->group(…)`, whose routes name a method as
     a string. The namespace of a group, from `Route::namespace('N')` or
     `'namespace' => 'N'`, comes before the class of an `'X@m'` action.
     A prefix counts as a literal string, a concatenation of them or
     `null`. Under any other prefix, such as `config('app.admin')`, or
     under an attributes array that spreads another, each route stays out,
     and a note counts it. A `prefix` key after the spread replaces it.
   - A group that loads a file, with `group(base_path('routes/x.php'))`,
     `__DIR__ . '/x.php'`, a literal path, or a `require` in its closure,
     gives its attributes to the routes of that file. The plugin finds such
     groups also in a closure that a call takes, such as `$this->routes(…)`
     in a service provider and `withRouting(then: …)` in
     `bootstrap/app.php`.
   - `routes/api.php` takes the prefix `/api`, as Laravel's default routing
     does, unless a group loads it.
   - Commands: a class with a `$signature` (or `$name`) that extends
     `Illuminate\Console\Command` makes `artisan <name>`, served by
     `handle`.
2. `symfony`:
   - `#[Route]` attributes (`Symfony\Component\Routing\Attribute\Route`
     and `…\Annotation\Route`) on methods, under the class's `#[Route]` as
     a prefix, with one entry per HTTP method of `methods:` and `ANY`
     without it. A class prefix that is not a literal string keeps every
     route of the class out, and a note counts them. The `methods:` of the
     class's `#[Route]` add to those of each method. A route without a path
     serves the path of the class. The
     constants `Request::METHOD_X` name a method too, here
     and in `Route::match`. A class `#[Route]` with no method routes serves with
     `__invoke`.
   - YAML routes in `config/routes.yaml` and `config/routes/**`, with
     `path`, `controller: X::m` and `methods`. A small reader of its own
     reads the maps and lists of route files, and skips the lines of a
     value that it does not read, such as a text after `>`.
   - Commands: `#[AsCommand(name: 'x')]` makes `x`, served by `__invoke` or
     `execute`.
3. `wordpress`: `add_action('hook', $callback)` and `add_filter`, as entry
   kind `message`, named `action <hook>` or `filter <hook>`. The callback
   may name a function (`'f'`, `f(...)`), a method (`[$this, 'm']`,
   `[X::class, 'm']`, `'X::m'`, `X::m(...)`, `$this->m(...)`), or a closure,
   which serves inline in the function around it. `X` may be `self`,
   `static`, `parent` or `__CLASS__`. The plugin reads a call at any depth
   of a file or function: in a closure, a `return`, an `&&` expression, a
   condition, a `switch` or a loop. A hook in a loop counts once. A note
   counts the hooks whose name or callback argument is missing or no
   literal string, and those in code that makes no symbol, such as an
   anonymous class or a function declared inside a function.

A note counts each registration that a plugin finds but leaves out: a
route under a group prefix that the plugin cannot read, a route or
resource action whose controller method sits off the map, such as
an action that a trait from `vendor/` gives, a resource route whose name or
controller the plugin cannot read, a Symfony route whose path it cannot read,
such as a constant or a list of paths by locale, a route or hook with a closure at file level,
which no symbol holds, a route or hook whose HTTP methods, options, handler
or callback the plugin cannot read, such as a variable, and a group that loads a file which the
plugin cannot find. The routes of such a file show without what the group
adds.

### Limits

The output's notes list these limits, and the help text repeats them:

1. Calls on values whose type the adapter cannot tell do not appear: an
   untyped parameter, a value from outside code, `$x->$name()`,
   `new $class`, variable functions and `call_user_func`.
2. A call through an interface or an abstract method points at that
   method; the viewer follows `implements` and `overrides` edges.
3. `__call`, `__callStatic` and `__get` hide what code runs; a call that
   only a `@method` tag explains counts as heuristic.
4. Laravel facades and the container count only for a facade of the
   project whose accessor returns `X::class` (heuristic), and for
   `app(X::class)` and its kin. A binding of an interface to a class stays
   unfollowed, and so does a facade or helper keyed by a string.
5. Code at file level, outside functions, makes no calls on the map, and a
   route closure at file level has no handler.
6. Classes from `vendor/` stay off the map; the adapter installs nothing,
   so their methods' return types count as unknown.
7. The resolver ignores the order of statements, and `instanceof` checks
   do not narrow a type.
8. Blade templates stay out, an anonymous class makes no symbol, and a
   function declared inside `if (!function_exists(…))` counts once.

The plugins read the syntax tree. A route that a loop or a computed URI
registers escapes them, and so do `Route::view` and `Route::redirect`, which
run no code of the project.
