<?php

// The laravel plugin: routes that Route:: calls register, with their
// groups, prefixes and resource routes, and artisan commands with a
// $signature.

declare(strict_types=1);

namespace Acu\Php\Plugins;

use Acu\Php\NameCtx;
use Acu\Php\SourceFile;
use Acu\Php\Sym;
use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Scalar\MagicConst;
use PhpParser\Node\Stmt;

/**
 * Finds Laravel's HTTP routes and console commands.
 */
final class Laravel implements Plugin
{
    /** @var array<string, string> The verb methods of Route, and the HTTP method each registers. */
    private const VERBS = [
        'get' => 'GET', 'post' => 'POST', 'put' => 'PUT', 'patch' => 'PATCH',
        'delete' => 'DELETE', 'options' => 'OPTIONS', 'any' => 'ANY',
    ];

    /** @var list<array{0: string, 1: string, 2: string}> The actions of a resource route: name, method, path after the resource. */
    private const RESOURCE = [
        ['index', 'GET', ''],
        ['create', 'GET', '/create'],
        ['store', 'POST', ''],
        ['show', 'GET', '/{id}'],
        ['edit', 'GET', '/{id}/edit'],
        ['update', 'PUT', '/{id}'],
        ['update', 'PATCH', '/{id}'],
        ['destroy', 'DELETE', '/{id}'],
    ];

    /** @var list<array{0: string, 1: string, 2: string}> The actions of a singleton route: name, method, path after the resource. */
    private const SINGLETON = [
        ['create', 'GET', '/create'],
        ['store', 'POST', ''],
        ['show', 'GET', ''],
        ['edit', 'GET', '/edit'],
        ['update', 'PUT', ''],
        ['update', 'PATCH', ''],
        ['destroy', 'DELETE', ''],
    ];

    /** @var array<string, string> Plurals whose singular no rule below gives, or which Laravel leaves as they are. */
    private const IRREGULAR = [
        'aliases' => 'alias', 'analyses' => 'analysis', 'analysis' => 'analysis', 'axes' => 'axis', 'buses' => 'bus', 'caches' => 'cache',
        'campuses' => 'campus', 'children' => 'child', 'cookies' => 'cookie', 'crises' => 'crisis', 'data' => 'data',
        'heroes' => 'hero', 'indices' => 'index', 'knives' => 'knife', 'leaves' => 'leaf', 'lives' => 'life',
        'matrices' => 'matrix', 'men' => 'man', 'movies' => 'movie', 'news' => 'news', 'people' => 'person',
        'pies' => 'pie', 'potatoes' => 'potato', 'quizzes' => 'quiz', 'series' => 'series', 'shoes' => 'shoe',
        'species' => 'species', 'status' => 'status', 'theses' => 'thesis', 'ties' => 'tie', 'women' => 'woman',
    ];

    /** @var array<string, string> Prefixes that Laravel's default routing gives a routes file, by path relative to the root. */
    private const FILE_PREFIXES = ['routes/api.php' => 'api'];

    /** The registry that collects the entry points. */
    private Registry $reg;

    /** @var array<string, SourceFile> The mapped files, keyed by path relative to the root. */
    private array $files = [];

    /** @var array<string, true> The files that a route group loads, by path relative to the root; the group's routes hold theirs. */
    private array $loaded = [];

    /** @var array<string, true> The files read so far, by path relative to the root. */
    private array $read = [];

    /** @var array<string, true> The files that the plugin reads now, by path relative to the root, to stop cycles. */
    private array $open = [];

    /** True in the first pass, which only finds the files that groups load. */
    private bool $scan = false;

    /**
     * Finds the routes and commands of every mapped file. A first pass finds
     * the route files that a group loads; the second reads those under the
     * group, and each other file alone.
     */
    public function run(Registry $reg, array $options): void
    {
        $this->reg = $reg;
        foreach ($reg->r->index->files as $f) {
            $this->files[$f->rel] = $f;
        }
        $bodies = $reg->bodies();
        foreach ([true, false] as $this->scan) {
            foreach ($bodies as [$f, $stmts, $sym, $ctx]) {
                if ($sym !== null) {
                    $this->stmts($stmts, $f, $sym, $ctx, self::root());
                } elseif ($this->scan || !isset($this->loaded[$f->rel])) {
                    $this->file($f, self::alone($f));
                }
            }
        }
        // Files that load each other sit under no group that the pass above reached.
        foreach (array_keys($this->loaded) as $rel) {
            if (!isset($this->read[$rel])) {
                $this->file($this->files[$rel], self::alone($this->files[$rel]));
            }
        }
        foreach ($reg->r->index->syms as $s) {
            if ($s->kind === 'class') {
                $this->command($s);
            }
        }
    }

    /**
     * Returns the attributes of no group.
     *
     * @return array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool}
     */
    private static function root(): array
    {
        return ['prefix' => [], 'controller' => null, 'namespace' => null, 'nested' => false];
    }

    /**
     * Returns the attributes that Laravel's default routing gives a file
     * that no group loads.
     *
     * @return array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool}
     */
    private static function alone(SourceFile $f): array
    {
        $group = self::root();
        if (isset(self::FILE_PREFIXES[$f->rel])) {
            $group['prefix'][] = self::FILE_PREFIXES[$f->rel];
        }
        return $group;
    }

    /**
     * Reads the routes at the top level of a file, under a group.
     *
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function file(SourceFile $f, array $group): void
    {
        if (isset($this->open[$f->rel])) {
            return;
        }
        $this->open[$f->rel] = true;
        if (!$this->scan) {
            $this->read[$f->rel] = true;
        }
        $this->stmts(Registry::topLevel($f), $f, null, $f->ctx ?? new NameCtx(''), $group);
        unset($this->open[$f->rel]);
    }

    /**
     * Finds the route registrations among statements, with the group
     * attributes around them.
     *
     * @param array<Node> $stmts
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function stmts(array $stmts, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        foreach (Registry::expressions($stmts) as $s) {
            $this->expression($s->expr, $f, $sym, $ctx, $group);
        }
        foreach ($stmts as $s) {
            if ($s instanceof Stmt\Return_ && $s->expr !== null) {
                $this->expression($s->expr, $f, $sym, $ctx, $group);
            }
        }
    }

    /**
     * Reads one expression: a chain on Route, a `require` inside a group,
     * or a call such as `$this->routes(function () { … })` whose closure
     * registers routes.
     *
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function expression(Expr $e, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        $chain = self::chain($e);
        if ($chain !== null) {
            $this->chainCall($chain, $f, $sym, $ctx, $group);
            return;
        }
        if ($e instanceof Expr\Include_) {
            if ($group['nested']) {
                $this->load($e->expr, $f, $group);
            }
            return;
        }
        while ($e instanceof Expr\MethodCall || $e instanceof Expr\StaticCall) {
            foreach ($e->args as $arg) {
                if ($arg instanceof Node\Arg && ($arg->value instanceof Expr\Closure || $arg->value instanceof Expr\ArrowFunction)) {
                    $this->routes($arg->value, $f, $sym, $ctx, $group);
                }
            }
            $e = $e instanceof Expr\MethodCall ? $e->var : null;
        }
    }

    /**
     * Reads the routes of a group: a closure, a file, or a list of them.
     *
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function routes(?Expr $routes, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        if ($routes instanceof Expr\Closure) {
            $this->stmts($routes->stmts, $f, $sym, $ctx, $group);
        } elseif ($routes instanceof Expr\ArrowFunction) {
            $this->expression($routes->expr, $f, $sym, $ctx, $group);
        } elseif ($routes instanceof Expr\Array_) {
            foreach ($routes->items as $item) {
                $this->routes($item?->value, $f, $sym, $ctx, $group);
            }
        } elseif ($routes !== null) {
            $this->load($routes, $f, $group);
        }
    }

    /**
     * Reads the routes of a file that a group loads, with the group's
     * attributes, or counts a file that the plugin cannot find.
     *
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function load(Expr $path, SourceFile $f, array $group): void
    {
        $abs = $this->path($path, $f);
        $target = $abs !== null ? $this->files[$this->relative($abs)] ?? null : null;
        if ($target === null) {
            if (!$this->scan) {
                $this->reg->miss('Laravel route groups load a file that sits off the map, or whose path the laravel plugin cannot read, so a route in such a file lacks what the group adds: %d.');
            }
            return;
        }
        if (!$this->scan) {
            $this->file($target, $group);
        } elseif ($target !== $f) {
            $this->loaded[$target->rel] = true;
        }
    }

    /**
     * Returns the path that an expression builds from literal strings,
     * `__DIR__`, `dirname(…)`, `base_path(…)` and `app_path(…)`, or null. A
     * path without a leading slash starts at the root.
     */
    private function path(?Expr $e, SourceFile $f): ?string
    {
        $file = $this->reg->p->root . '/' . $f->rel;
        if ($e instanceof MagicConst\Dir) {
            return dirname($file);
        }
        if ($e instanceof MagicConst\File) {
            return $file;
        }
        if ($e instanceof Expr\BinaryOp\Concat) {
            $l = $this->path($e->left, $f);
            $r = $this->path($e->right, $f);
            return $l !== null && $r !== null ? $l . $r : null;
        }
        if ($e instanceof Expr\FuncCall && $e->name instanceof Node\Name) {
            $name = strtolower($e->name->getLast());
            $arg = Registry::arg($e->args, 0, 'path');
            if ($name === 'dirname') {
                $inner = $this->path($arg, $f);
                return $inner !== null && count($e->args) === 1 ? dirname($inner) : null;
            }
            if ($name === 'base_path' || $name === 'app_path') {
                $inner = $arg !== null ? $this->path($arg, $f) : '';
                return $inner !== null ? $this->reg->p->root . ($name === 'app_path' ? '/app/' : '/') . $inner : null;
            }
        }
        return Registry::string($e);
    }

    /**
     * Returns a path relative to the root, with `.` and `..` worked out.
     */
    private function relative(string $path): string
    {
        $root = $this->reg->p->root . '/';
        $parts = [];
        foreach (explode('/', str_starts_with($path, '/') ? $path : $root . $path) as $part) {
            if ($part === '..') {
                array_pop($parts);
            } elseif ($part !== '' && $part !== '.') {
                $parts[] = $part;
            }
        }
        $abs = '/' . implode('/', $parts);
        return str_starts_with($abs, $root) ? substr($abs, strlen($root)) : $abs;
    }

    /**
     * Flattens `Route::a(…)->b(…)->c(…)` into its calls, first to last, or
     * returns null when the base is no static call on Route.
     *
     * @return list<array{name: string, args: array<Node>, node: Expr}>|null
     */
    private static function chain(Expr $e): ?array
    {
        $calls = [];
        while ($e instanceof Expr\MethodCall) {
            if (!$e->name instanceof Node\Identifier) {
                return null;
            }
            array_unshift($calls, ['name' => strtolower($e->name->toString()), 'args' => $e->args, 'node' => $e]);
            $e = $e->var;
        }
        if (!$e instanceof Expr\StaticCall || !$e->class instanceof Node\Name || !$e->name instanceof Node\Identifier) {
            return null;
        }
        $cls = strtolower($e->class->toString());
        if ($cls !== 'route' && $cls !== 'illuminate\support\facades\route') {
            return null;
        }
        array_unshift($calls, ['name' => strtolower($e->name->toString()), 'args' => $e->args, 'node' => $e]);
        return $calls;
    }

    /**
     * Reads one chain: the group attributes it sets, then the route,
     * resource or group it registers.
     *
     * @param list<array{name: string, args: array<Node>, node: Expr}> $chain
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function chainCall(array $chain, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        foreach ($chain as $i => $call) {
            $args = $call['args'];
            switch ($call['name']) {
                case 'prefix':
                    $group['prefix'][] = self::prefix(Registry::arg($args, 0, 'prefix'));
                    break;
                case 'controller':
                    $group['controller'] = self::controller(Registry::arg($args, 0, 'controller'), $sym);
                    break;
                case 'namespace':
                    $group['namespace'] = $this->namespace($group['namespace'], Registry::arg($args, 0, 'namespace'), $sym);
                    break;
                case 'group':
                    $first = Registry::arg($args, 0, 'attributes');
                    $routes = $first ?? Registry::arg($args, 0, 'callback');
                    if (count($args) > 1) {
                        if (!$first instanceof Expr\Array_) {
                            if (!$this->scan) {
                                $this->reg->miss('Laravel route groups whose attributes the laravel plugin cannot read, such as a variable, stay out: %d.');
                            }
                            return;
                        }
                        $prefix = '';
                        foreach ($first->items as $item) {
                            $key = $item !== null ? Registry::string($item->key) : null;
                            if ($item !== null && ($item->unpack || ($item->key !== null && $key === null))) {
                                // Such an item may set the prefix; a later literal `prefix` replaces it.
                                $prefix = null;
                            } elseif ($key === 'prefix') {
                                $prefix = self::prefix($item->value);
                            } elseif ($key === 'controller') {
                                $group['controller'] = self::controller($item->value, $sym);
                            } elseif ($key === 'namespace') {
                                $group['namespace'] = $this->namespace($group['namespace'], $item->value, $sym);
                            }
                        }
                        $group['prefix'][] = $prefix;
                        $routes = Registry::arg($args, 1, 'routes');
                    }
                    $group['nested'] = true;
                    $this->routes($routes, $f, $sym, $ctx, $group);
                    return;
                case 'match':
                    [$methods, $unread] = Registry::httpMethods(Registry::arg($args, 0, 'methods'));
                    if ($unread && !$this->scan) {
                        $this->reg->miss('Laravel routes list an HTTP method that the laravel plugin cannot read, such as a variable; that method stays out, and so does a route with no other: %d.');
                    }
                    $this->route(array_values(array_unique($methods)), Registry::arg($args, 1, 'uri'), Registry::arg($args, 2, 'action'), $call['node'], $f, $sym, $ctx, $group);
                    return;
                case 'resource':
                case 'apiresource':
                case 'singleton':
                case 'apisingleton':
                    $this->resource($call['name'], Registry::arg($args, 0, 'name'), Registry::arg($args, 1, 'controller'), Registry::arg($args, 2, 'options'), array_slice($chain, $i + 1), $call['node'], $f, $sym, $ctx, $group);
                    return;
                case 'resources':
                case 'apiresources':
                case 'singletons':
                case 'apisingletons':
                    $this->resources(substr($call['name'], 0, -1), $args, array_slice($chain, $i + 1), $call['node'], $f, $sym, $ctx, $group);
                    return;
                default:
                    if (isset(self::VERBS[$call['name']])) {
                        $this->route([self::VERBS[$call['name']]], Registry::arg($args, 0, 'uri'), Registry::arg($args, 1, 'action'), $call['node'], $f, $sym, $ctx, $group);
                        return;
                    }
            }
        }
    }

    /**
     * Returns the path that a group's prefix gives: empty for none or for
     * `null`, and null when it is no literal string.
     */
    private static function prefix(?Expr $e): ?string
    {
        if ($e === null || ($e instanceof Expr\ConstFetch && strtolower($e->name->toString()) === 'null')) {
            return '';
        }
        return Registry::string($e);
    }

    /**
     * Counts a route that stays out because the prefix of a group around it
     * is one that the plugin cannot read.
     */
    private function unreadPrefix(): void
    {
        $this->reg->miss('Laravel routes under a prefix that the laravel plugin cannot read, such as a call to config(), stay out: %d.');
    }

    /**
     * Adds one route for each HTTP method.
     *
     * @param list<string> $methods
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function route(array $methods, ?Expr $uri, ?Expr $action, Expr $node, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        $path = Registry::string($uri);
        if ($path === null || $methods === [] || $this->scan) {
            return;
        }
        [$handler, $inline] = $this->action($action, $sym, $ctx, $group);
        if ($handler === null) {
            return;
        }
        if (in_array(null, $group['prefix'], true)) {
            foreach ($methods as $ignored) {
                $this->unreadPrefix();
            }
            return;
        }
        $full = Registry::join([...$group['prefix'], $path]);
        foreach ($methods as $method) {
            $this->reg->add('laravel', 'http', $method . ' ' . $full, $handler, $sym, $f, $node->getStartLine(), ['method' => $method, 'path' => $full], $inline);
        }
    }

    /**
     * Resolves a route's action to the ID of its handler, and whether it
     * serves inline; counts an action that resolves to nothing.
     *
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     * @return array{0: ?string, 1: bool}
     */
    private function action(?Expr $action, ?Sym $sym, NameCtx $ctx, array $group): array
    {
        $r = $this->reg->r;
        if ($action instanceof Expr\Closure || $action instanceof Expr\ArrowFunction) {
            if ($sym === null) {
                $this->reg->miss('Routes with a closure at file level stay out, because no symbol holds the closure: %d.');
                return [null, false];
            }
            return [$sym->id, true];
        }
        $cls = null;
        $method = null;
        if ($action instanceof Expr\Array_ && count($action->items) === 2) {
            $cls = Registry::string($action->items[0]?->value, $ctx, $sym?->owner);
            $method = Registry::string($action->items[1]?->value);
        } elseif (($c = Registry::classConst($action, $sym?->owner)) !== null) {
            $cls = $c;
            $method = '__invoke';
        } elseif (($s = Registry::string($action)) !== null) {
            if (str_contains($s, '@')) {
                [$cls, $method] = explode('@', $s, 2);
                $cls = $this->named($cls, $ctx, $group['namespace']);
            } elseif ($group['controller'] !== null) {
                $cls = $this->named($group['controller'], $ctx, $group['namespace']);
                $method = $s;
            }
        }
        if ($cls === null || $method === null) {
            $this->reg->miss('Routes whose action the laravel plugin cannot read, such as a variable, stay out: %d.');
            return [null, false];
        }
        $m = $r->method($cls, $method);
        if ($m === null) {
            $this->reg->miss('Routes that name a controller method off the map stay out: %d.');
            return [null, false];
        }
        return [$m->id, false];
    }

    /**
     * Returns the controller that a group sets: `X::class` with a leading
     * backslash, because no namespace of a group applies to it, or a string
     * as written.
     */
    private static function controller(?Expr $e, ?Sym $sym): ?string
    {
        $cls = Registry::classConst($e, $sym?->owner);
        return $cls !== null ? '\\' . $cls : Registry::string($e);
    }

    /**
     * Returns the namespace of a group inside another: joined to the outer
     * one, unless it starts with a backslash. False stands for a namespace
     * that the plugin cannot read. `$this->x` gives the default value of the
     * property, as in the RouteServiceProvider of older Laravel versions.
     */
    private function namespace(string|false|null $outer, ?Expr $e, ?Sym $sym): string|false|null
    {
        if ($e instanceof Expr\PropertyFetch && Registry::isThis($e->var) && $e->name instanceof Node\Identifier) {
            $prop = $this->reg->r->property($sym?->owner?->fqn, $e->name->toString());
            $e = $prop !== null ? self::initial($prop) : null;
        }
        if ($e === null || ($e instanceof Expr\ConstFetch && strtolower($e->name->toString()) === 'null')) {
            return $outer;
        }
        $ns = Registry::string($e);
        if ($ns === null || $outer === false) {
            return $ns !== null && str_starts_with($ns, '\\') ? trim($ns, '\\') : false;
        }
        return $outer === null || str_starts_with($ns, '\\') ? trim($ns, '\\') : $outer . '\\' . trim($ns, '\\');
    }

    /**
     * Returns the class that a string such as `HomeController` names under
     * the namespace of the groups around it, or null when the plugin cannot
     * read that namespace. The base namespace `App\Http\Controllers`, which
     * older Laravel versions set outside the routes file, counts too.
     */
    private function named(string $cls, NameCtx $ctx, string|false|null $ns): ?string
    {
        $base = 'App\\Http\\Controllers\\';
        if (str_starts_with($cls, '\\')) {
            return ltrim($cls, '\\');
        }
        if ($ns === false) {
            return $this->reg->r->cls($cls) !== null && str_contains($cls, '\\') ? $cls : null;
        }
        if ($ns !== null && $ns !== '') {
            $cls = str_starts_with($cls, $ns . '\\') ? $cls : $ns . '\\' . $cls;
            return $this->reg->r->cls($cls) !== null ? $cls : $base . $cls;
        }
        foreach ([$ctx->resolveClass($cls), $cls] as $name) {
            if ($this->reg->r->cls($name) !== null) {
                return $name;
            }
        }
        return $base . $cls;
    }

    /**
     * Returns the default value of a property, as the code declares it, or null.
     */
    private static function initial(Sym $prop): ?Expr
    {
        foreach ($prop->node instanceof Stmt\Property ? $prop->node->props : [] as $item) {
            if ($item->name->toString() === $prop->name) {
                return $item->default;
            }
        }
        return null;
    }

    /**
     * Adds the routes of each entry of `Route::resources` and its kin, which
     * map a resource's name to its controller.
     *
     * @param string $kind The method that registers one entry, such as `apiresource`.
     * @param array<Node> $args
     * @param list<array{name: string, args: array<Node>, node: Expr}> $rest
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function resources(string $kind, array $args, array $rest, Expr $node, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        if ($this->scan) {
            return;
        }
        $map = Registry::arg($args, 0, str_ends_with($kind, 'singleton') ? 'singletons' : 'resources');
        if (!$map instanceof Expr\Array_) {
            $this->unreadResource();
            return;
        }
        foreach ($map->items as $item) {
            if ($item === null || $item->unpack) {
                $this->unreadResource();
                continue;
            }
            $this->resource($kind, $item->key, $item->value, Registry::arg($args, 1, 'options'), $rest, $node, $f, $sym, $ctx, $group);
        }
    }

    /**
     * Counts a resource route whose name or controller the plugin cannot read.
     */
    private function unreadResource(): void
    {
        $this->reg->miss('Laravel resource routes whose name or controller the laravel plugin cannot read, such as a variable, stay out: %d.');
    }

    /**
     * Adds the routes of `Route::resource`, `apiResource`, `singleton` or
     * `apiSingleton`, with the options `only`, `except`, `shallow`,
     * `parameters`, `creatable` and `destroyable`: in the options array, or
     * later in the chain, where a call replaces the option of its name, as
     * in Laravel. Counts each action that the controller lacks.
     *
     * @param string $kind The method of Route, in lower case.
     * @param list<array{name: string, args: array<Node>, node: Expr}> $rest
     * @param array{prefix: list<?string>, controller: ?string, namespace: string|false|null, nested: bool} $group
     */
    private function resource(string $kind, ?Expr $nameExpr, ?Expr $controller, ?Expr $array, array $rest, Expr $node, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        if ($this->scan) {
            return;
        }
        $api = str_starts_with($kind, 'api');
        $singleton = str_ends_with($kind, 'singleton');
        $name = Registry::string($nameExpr);
        $cls = Registry::classConst($controller, $sym?->owner);
        if ($cls === null && ($string = Registry::string($controller)) !== null) {
            $cls = $this->named($string, $ctx, $group['namespace']);
        }
        if ($name === null || $cls === null) {
            $this->unreadResource();
            return;
        }
        $options = self::options($array, $rest);
        if ($options === null) {
            $this->reg->miss('Laravel resource routes with an option that the laravel plugin cannot read, such as a variable, stay out: %d.');
            return;
        }
        $table = $singleton ? self::SINGLETON : self::RESOURCE;
        if ($singleton) {
            $actions = ['show', 'edit', 'update'];
            if (isset($options['creatable'])) {
                $actions = [...$actions, 'create', 'store', 'destroy'];
            } elseif (isset($options['destroyable'])) {
                $actions[] = 'destroy';
            }
            if ($api) {
                $options['only'] ??= array_values(array_diff(['store', 'show', 'update', 'destroy'], $options['except'] ?? []));
            }
        } else {
            $actions = array_column($table, 0);
            if ($api) {
                $actions = array_values(array_diff($actions, ['create', 'edit']));
            }
        }
        if (isset($options['only'])) {
            $actions = array_intersect($actions, $options['only']);
        }
        if (isset($options['except'])) {
            $actions = array_diff($actions, $options['except']);
        }
        // Laravel takes what stands before the last slash as a prefix.
        $slash = strrpos($name, '/');
        $prefix = $slash !== false ? [substr($name, 0, $slash)] : [];
        $segments = explode('.', $slash !== false ? substr($name, $slash + 1) : $name);
        $last = end($segments);
        $param = fn (string $seg): string => '{' . (isset($options['parameters'][$seg]) ? str_replace('-', '_', $options['parameters'][$seg]) : self::singular($seg)) . '}';
        $base = [];
        foreach (array_slice($segments, 0, -1) as $seg) {
            $base[] = $seg;
            $base[] = $param($seg);
        }
        $lacking = [];
        foreach ($table as [$action, $method, $suffix]) {
            if (!in_array($action, $actions, true)) {
                continue;
            }
            $m = $this->reg->r->method($cls, $action);
            if ($m === null) {
                $lacking[$action] = true;
                continue;
            }
            if (in_array(null, $group['prefix'], true)) {
                $this->unreadPrefix();
                continue;
            }
            // A shallow route that names one item leaves the parents out.
            $outer = !$singleton && ($options['shallow'] ?? false) && str_contains($suffix, '{id}') ? [] : $base;
            $full = Registry::join([...$group['prefix'], ...$prefix, ...$outer, $last, str_replace('{id}', $param($last), $suffix)]);
            $this->reg->add('laravel', 'http', $method . ' ' . $full, $m->id, $sym, $f, $node->getStartLine(), ['method' => $method, 'path' => $full]);
        }
        foreach ($lacking as $ignored) {
            $this->reg->miss('Laravel resource route actions whose controller method sits off the map stay out: %d.');
        }
    }

    /**
     * Reads the options of a resource route from its options array and from
     * the calls after it, or returns null when one is not literal.
     *
     * @param list<array{name: string, args: array<Node>, node: Expr}> $rest
     * @return array{only?: list<string>, except?: list<string>, shallow?: bool, parameters?: array<string, string>, creatable?: true, destroyable?: true}|null
     */
    private static function options(?Expr $array, array $rest): ?array
    {
        $out = [];
        if ($array !== null && !$array instanceof Expr\Array_) {
            return null;
        }
        foreach ($array?->items ?? [] as $item) {
            $key = Registry::string($item->key);
            $value = match ($key) {
                'only', 'except' => Registry::strings($item->value),
                'shallow' => self::bool($item->value),
                'parameters' => self::parameters($item->value),
                // Laravel turns these on when the key is there, whatever it holds.
                'creatable', 'destroyable' => self::bool($item->value) === null ? null : true,
                default => false,
            };
            if ($value === null || $item->unpack) {
                return null;
            }
            if (in_array($key, ['only', 'except', 'shallow', 'parameters', 'creatable', 'destroyable'], true)) {
                $out[$key] = $value;
            }
        }
        foreach ($rest as $call) {
            $args = $call['args'];
            switch ($call['name']) {
                case 'only':
                case 'except':
                    $out[$call['name']] = self::actionNames($args);
                    break;
                case 'shallow':
                    $out['shallow'] = $args === [] ? true : self::bool(Registry::arg($args, 0, 'shallow'));
                    break;
                case 'creatable':
                case 'destroyable':
                    $out[$call['name']] = true;
                    break;
                case 'parameters':
                    $out['parameters'] = self::parameters(Registry::arg($args, 0, 'parameters'));
                    break;
                case 'parameter':
                    $from = Registry::string(Registry::arg($args, 0, 'previous'));
                    $to = Registry::string(Registry::arg($args, 1, 'new'));
                    if ($from === null || $to === null) {
                        return null;
                    }
                    $out['parameters'][$from] = $to;
            }
            if (in_array(null, $out, true)) {
                return null;
            }
        }
        return $out;
    }

    /**
     * Returns the value of a literal `true` or `false`, or null.
     */
    private static function bool(?Expr $e): ?bool
    {
        return match ($e instanceof Expr\ConstFetch ? strtolower($e->name->toString()) : '') {
            'true' => true,
            'false' => false,
            default => null,
        };
    }

    /**
     * Returns the parameter names that the option `parameters` gives, keyed
     * by resource, or null when one is no literal string. The text
     * `singular` asks for Laravel's default names.
     *
     * @return array<string, string>|null
     */
    private static function parameters(?Expr $e): ?array
    {
        if (!$e instanceof Expr\Array_) {
            return Registry::string($e) === 'singular' ? [] : null;
        }
        $out = [];
        foreach ($e->items as $item) {
            $key = Registry::string($item->key);
            $value = Registry::string($item->value);
            if ($key === null || $value === null) {
                return null;
            }
            $out[$key] = $value;
        }
        return $out;
    }

    /**
     * Returns the actions that a call of `only` or `except` names, in one
     * array or as one argument each, or null when one is no literal string.
     *
     * @param array<Node> $args
     * @return list<string>|null
     */
    private static function actionNames(array $args): ?array
    {
        if (count($args) < 2) {
            return Registry::strings(Registry::arg($args, 0, 'methods'));
        }
        $out = [];
        foreach ($args as $arg) {
            $name = $arg instanceof Node\Arg ? Registry::string($arg->value) : null;
            if ($name === null) {
                return null;
            }
            $out[] = $name;
        }
        return $out;
    }

    /**
     * Returns the singular of an English resource name, as Laravel names a
     * route parameter. Only the last word of a name such as `order-statuses`
     * takes the singular.
     */
    private static function singular(string $word): string
    {
        $word = str_replace('-', '_', $word);
        $cut = strrpos($word, '_');
        $head = $cut === false ? '' : substr($word, 0, $cut + 1);
        $last = substr($word, strlen($head));
        if (isset(self::IRREGULAR[strtolower($last)])) {
            // The first letter keeps its case, as in `People`.
            return $head . $last[0] . substr(self::IRREGULAR[strtolower($last)], 1);
        }
        return $head . match (true) {
            preg_match('/(status|alias|campus|virus|bonus|focus)es$/i', $last) === 1,
            preg_match('/(ss|sh|ch|x)es$/i', $last) === 1 => substr($last, 0, -2),
            preg_match('/([^aeiou]|qu)ies$/i', $last) === 1 => substr($last, 0, -3) . 'y',
            preg_match('/(ss|status|virus|campus|bonus|bus|focus)$/i', $last) === 1 => $last,
            str_ends_with($last, 's') => substr($last, 0, -1),
            default => $last,
        };
    }

    /**
     * Adds an artisan command: a class with a `$signature` (or `$name`)
     * that extends Laravel's Command, served by its `handle` method.
     */
    private function command(Sym $cls): void
    {
        $r = $this->reg->r;
        $top = null;
        foreach ($r->chain($cls) as $c) {
            if ($c->kind === 'class' && $c->extends !== null && $r->cls($c->extends) === null) {
                $top = $c->extends;
            }
        }
        if ($top === null || strcasecmp($top, 'Illuminate\\Console\\Command') !== 0) {
            return;
        }
        $prop = $r->property($cls->fqn, 'signature') ?? $r->property($cls->fqn, 'name');
        $value = $prop !== null ? Registry::string(self::initial($prop)) : null;
        if ($value === null) {
            return;
        }
        $name = preg_split('/[\s{]/', trim($value), 2)[0] ?? '';
        $handle = $r->method($cls->fqn, 'handle') ?? $r->method($cls->fqn, '__invoke');
        if ($name === '' || $handle === null || $prop === null) {
            return;
        }
        $this->reg->add('laravel', 'cli', 'artisan ' . $name, $handle->id, null, $prop->file, $prop->line);
    }
}
