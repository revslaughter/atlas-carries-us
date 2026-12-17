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

    /** @var array<string, string> Prefixes that Laravel's default routing gives a routes file, by path relative to the root. */
    private const FILE_PREFIXES = ['routes/api.php' => 'api'];

    /** The registry that collects the entry points. */
    private Registry $reg;

    /**
     * Finds the routes and commands of every mapped file.
     */
    public function run(Registry $reg, array $options): void
    {
        $this->reg = $reg;
        foreach ($reg->bodies() as [$f, $stmts, $sym, $ctx]) {
            $prefix = $sym === null && isset(self::FILE_PREFIXES[$f->rel]) ? [self::FILE_PREFIXES[$f->rel]] : [];
            $this->stmts($stmts, $f, $sym, $ctx, ['prefix' => $prefix, 'controller' => null]);
        }
        foreach ($reg->r->index->syms as $s) {
            if ($s->kind === 'class') {
                $this->command($s);
            }
        }
    }

    /**
     * Finds the route registrations among statements, with the group
     * attributes around them.
     *
     * @param array<Node> $stmts
     * @param array{prefix: list<string>, controller: ?string} $group
     */
    private function stmts(array $stmts, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        foreach (Registry::expressions($stmts) as $s) {
            $chain = self::chain($s->expr);
            if ($chain !== null) {
                $this->chainCall($chain, $f, $sym, $ctx, $group);
            }
        }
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
     * @param array{prefix: list<string>, controller: ?string} $group
     */
    private function chainCall(array $chain, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        foreach ($chain as $i => $call) {
            $args = $call['args'];
            switch ($call['name']) {
                case 'prefix':
                    $p = Registry::string(Registry::arg($args, 0, 'prefix'));
                    if ($p !== null) {
                        $group['prefix'][] = $p;
                    }
                    break;
                case 'controller':
                    $group['controller'] = Registry::classConst(Registry::arg($args, 0, 'controller')) ?? Registry::string(Registry::arg($args, 0, 'controller'));
                    break;
                case 'group':
                    $first = Registry::arg($args, 0, 'attributes');
                    $fn = $first;
                    if ($first instanceof Expr\Array_) {
                        foreach ($first->items as $item) {
                            $key = $item !== null ? Registry::string($item->key) : null;
                            if ($key === 'prefix') {
                                $p = Registry::string($item->value);
                                if ($p !== null) {
                                    $group['prefix'][] = $p;
                                }
                            } elseif ($key === 'controller') {
                                $group['controller'] = Registry::classConst($item->value) ?? Registry::string($item->value);
                            }
                        }
                        $fn = Registry::arg($args, 1, 'routes');
                    }
                    if ($fn instanceof Expr\Closure) {
                        $this->stmts($fn->stmts, $f, $sym, $ctx, $group);
                    } elseif ($fn instanceof Expr\ArrowFunction) {
                        $chain2 = self::chain($fn->expr);
                        if ($chain2 !== null) {
                            $this->chainCall($chain2, $f, $sym, $ctx, $group);
                        }
                    }
                    return;
                case 'match':
                    $methods = Registry::strings(Registry::arg($args, 0, 'methods')) ?? [];
                    $this->route(array_map('strtoupper', $methods), Registry::arg($args, 1, 'uri'), Registry::arg($args, 2, 'action'), $call['node'], $f, $sym, $ctx, $group);
                    return;
                case 'resource':
                case 'apiresource':
                    $this->resource($call['name'] === 'apiresource', $args, array_slice($chain, $i + 1), $call['node'], $f, $sym, $ctx, $group);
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
     * Adds one route for each HTTP method.
     *
     * @param list<string> $methods
     * @param array{prefix: list<string>, controller: ?string} $group
     */
    private function route(array $methods, ?Expr $uri, ?Expr $action, Expr $node, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        $path = Registry::string($uri);
        if ($path === null || $methods === []) {
            return;
        }
        $full = Registry::join([...$group['prefix'], $path]);
        [$handler, $inline] = $this->action($action, $sym, $ctx, $group);
        if ($handler === null) {
            return;
        }
        foreach ($methods as $method) {
            $this->reg->add('laravel', 'http', $method . ' ' . $full, $handler, $sym, $f, $node->getStartLine(), ['method' => $method, 'path' => $full], $inline);
        }
    }

    /**
     * Resolves a route's action to the ID of its handler, and whether it
     * serves inline; counts an action that resolves to nothing.
     *
     * @param array{prefix: list<string>, controller: ?string} $group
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
            $cls = Registry::classConst($action->items[0]?->value) ?? Registry::string($action->items[0]?->value);
            $method = Registry::string($action->items[1]?->value);
        } elseif (($c = Registry::classConst($action)) !== null) {
            $cls = $c;
            $method = '__invoke';
        } elseif (($s = Registry::string($action)) !== null) {
            if (str_contains($s, '@')) {
                [$cls, $method] = explode('@', $s, 2);
                $cls = $r->cls($ctx->resolveClass($cls)) !== null ? $ctx->resolveClass($cls) : 'App\\Http\\Controllers\\' . ltrim($cls, '\\');
            } elseif ($group['controller'] !== null) {
                $cls = $group['controller'];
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
     * Adds the routes of `Route::resource` or `Route::apiResource`, narrowed
     * by `only` and `except` later in the chain.
     *
     * @param array<Node> $args
     * @param list<array{name: string, args: array<Node>, node: Expr}> $rest
     * @param array{prefix: list<string>, controller: ?string} $group
     */
    private function resource(bool $api, array $args, array $rest, Expr $node, SourceFile $f, ?Sym $sym, NameCtx $ctx, array $group): void
    {
        $name = Registry::string(Registry::arg($args, 0, 'name'));
        $cls = Registry::classConst(Registry::arg($args, 1, 'controller'));
        if ($name === null || $cls === null) {
            return;
        }
        $actions = array_column(self::RESOURCE, 0);
        if ($api) {
            $actions = array_values(array_diff($actions, ['create', 'edit']));
        }
        foreach ($rest as $call) {
            $list = Registry::strings(Registry::arg($call['args'], 0, 'methods'));
            if ($list === null) {
                continue;
            }
            if ($call['name'] === 'only') {
                $actions = array_values(array_intersect($actions, $list));
            } elseif ($call['name'] === 'except') {
                $actions = array_values(array_diff($actions, $list));
            }
        }
        $segments = explode('.', $name);
        $base = [];
        foreach ($segments as $i => $seg) {
            $base[] = $seg;
            if ($i < count($segments) - 1) {
                $base[] = '{' . self::singular($seg) . '}';
            }
        }
        $param = '{' . self::singular(end($segments)) . '}';
        foreach (self::RESOURCE as [$action, $method, $suffix]) {
            if (!in_array($action, $actions, true)) {
                continue;
            }
            $m = $this->reg->r->method($cls, $action);
            if ($m === null) {
                continue;
            }
            $full = Registry::join([...$group['prefix'], ...$base, str_replace('{id}', $param, $suffix)]);
            $this->reg->add('laravel', 'http', $method . ' ' . $full, $m->id, $sym, $f, $node->getStartLine(), ['method' => $method, 'path' => $full]);
        }
    }

    /**
     * Returns the singular of an English resource name, as Laravel names a route parameter.
     */
    private static function singular(string $word): string
    {
        $word = str_replace('-', '_', $word);
        if (str_ends_with($word, 'ies')) {
            return substr($word, 0, -3) . 'y';
        }
        if (preg_match('/(ss|sh|ch|x)es$/', $word) === 1) {
            return substr($word, 0, -2);
        }
        if (str_ends_with($word, 's') && !str_ends_with($word, 'ss')) {
            return substr($word, 0, -1);
        }
        return $word;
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
        $node = $prop?->node;
        $value = null;
        if ($node instanceof Stmt\Property) {
            foreach ($node->props as $item) {
                if ($item->name->toString() === $prop->name) {
                    $value = Registry::string($item->default);
                }
            }
        }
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
