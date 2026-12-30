<?php

// The wordpress plugin: hooks that add_action and add_filter register,
// which act as WordPress's entry points.

declare(strict_types=1);

namespace Acu\Php\Plugins;

use Acu\Php\Index;
use Acu\Php\NameCtx;
use Acu\Php\SourceFile;
use Acu\Php\Sym;
use Acu\Php\Walk;
use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\NodeFinder;

/**
 * Finds WordPress actions and filters.
 */
final class WordPress implements Plugin
{
    /** @var array<string, string> The registering functions, and the word each gives the entry. */
    private const HOOKS = ['add_action' => 'action', 'add_filter' => 'filter'];

    /** The registry that collects the entry points. */
    private Registry $reg;

    /** @var array<int, true> The hook calls read so far, by object ID. */
    private array $read = [];

    /**
     * Finds the hooks in every mapped file and function body, at any depth:
     * in a closure, a condition, a loop or any other expression. It counts
     * the hooks in code that makes no symbol.
     */
    public function run(Registry $reg, array $options): void
    {
        $this->reg = $reg;
        foreach ($reg->bodies() as [$f, $stmts, $sym, $ctx]) {
            Walk::nodes($stmts, function (Node $n) use ($f, $sym, $ctx): void {
                if ($n instanceof Expr\FuncCall && self::word($n) !== null) {
                    $this->read[spl_object_id($n)] = true;
                    $this->hook($n, $f, $sym, $ctx);
                }
            });
        }
        $finder = new NodeFinder();
        foreach ($reg->r->index->files as $f) {
            foreach ($finder->findInstanceOf($f->stmts, Expr\FuncCall::class) as $call) {
                if (self::word($call) !== null && !isset($this->read[spl_object_id($call)])) {
                    $reg->miss('WordPress hooks in code that makes no symbol, such as an anonymous class, stay out: %d.');
                }
            }
        }
    }

    /**
     * Returns the word that a call's entry takes, `action` or `filter`, or
     * null when the call registers no hook.
     */
    private static function word(Expr\FuncCall $call): ?string
    {
        if (!$call->name instanceof Node\Name || $call->isFirstClassCallable()) {
            return null;
        }
        return self::HOOKS[strtolower($call->name->getLast())] ?? null;
    }

    /**
     * Adds the hook that a call registers, or counts one that stays out.
     */
    private function hook(Expr\FuncCall $call, SourceFile $f, ?Sym $sym, NameCtx $ctx): void
    {
        $word = self::word($call);
        $hook = Registry::string(Registry::arg($call->args, 0, 'hook_name'), $ctx, $sym?->owner);
        $callback = Registry::arg($call->args, 1, 'callback');
        if ($hook === null || $callback === null) {
            $this->reg->miss('WordPress hooks whose name or callback argument the wordpress plugin cannot read, such as a variable, stay out: %d.');
            return;
        }
        if ($callback instanceof Expr\Closure || $callback instanceof Expr\ArrowFunction) {
            if ($sym === null) {
                $this->reg->miss('WordPress hooks with a closure at file level stay out, because no symbol holds the closure: %d.');
                return;
            }
            $this->reg->add('wordpress', 'message', $word . ' ' . $hook, $sym->id, $sym, $f, $call->getStartLine(), [], true);
            return;
        }
        $handler = $this->callback($callback, $sym?->owner, $ctx);
        if ($handler === false) {
            $this->reg->miss('WordPress hooks whose callback the wordpress plugin cannot read, such as a variable, stay out: %d.');
            return;
        }
        if ($handler === null) {
            $this->reg->miss('WordPress hooks whose callback sits off the map stay out: %d.');
            return;
        }
        $this->reg->add('wordpress', 'message', $word . ' ' . $hook, $handler->id, $sym, $f, $call->getStartLine());
    }

    /**
     * Resolves a callback: `'f'`, `'X::m'`, `[$this, 'm']`, `[X::class, 'm']`,
     * `['X', 'm']`, or a first-class callable such as `self::m(...)`. In each
     * form, `X` may be `self`, `static`, `parent` or `__CLASS__`.
     *
     * @param Sym|null $cls The class around the call.
     * @return Sym|false|null The function or method, null when it sits off the map, or false when the plugin cannot read the callback.
     */
    private function callback(Expr $cb, ?Sym $cls, NameCtx $ctx): Sym|false|null
    {
        $r = $this->reg->r;
        if ($cb instanceof Expr\CallLike && $cb->isFirstClassCallable()) {
            if ($cb instanceof Expr\FuncCall && $cb->name instanceof Node\Name) {
                return $r->function($cb->name);
            }
            if ($cb instanceof Expr\StaticCall && $cb->class instanceof Node\Name && $cb->name instanceof Node\Identifier) {
                return $r->method(Index::className($cb->class, $cls), $cb->name->toString());
            }
            if ($cb instanceof Expr\MethodCall && Registry::isThis($cb->var) && $cb->name instanceof Node\Identifier) {
                return $r->method($cls?->fqn, $cb->name->toString());
            }
            return false;
        }
        if ($cb instanceof Expr\Array_ && count($cb->items) === 2) {
            $target = $cb->items[0]?->value;
            $class = Registry::isThis($target) ? $cls?->fqn : Registry::string($target, $ctx, $cls);
            $method = Registry::string($cb->items[1]?->value, $ctx, $cls);
            return $class !== null && $method !== null ? $r->method(self::named($class, $cls), $method) : false;
        }
        $name = Registry::string($cb, $ctx, $cls);
        if ($name === null) {
            return false;
        }
        if (str_contains($name, '::')) {
            [$class, $method] = explode('::', $name, 2);
            return $r->method(self::named($class, $cls), $method);
        }
        return $r->index->functions[strtolower(ltrim($name, '\\'))] ?? null;
    }

    /**
     * Returns the class that a string names, with `self`, `static` and
     * `parent` taken from the class around the call.
     */
    private static function named(string $name, ?Sym $cls): ?string
    {
        $name = ltrim($name, '\\');
        return $name !== '' ? Index::className(new Node\Name($name), $cls) : null;
    }
}
