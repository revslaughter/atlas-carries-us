<?php

// The wordpress plugin: hooks that add_action and add_filter register,
// which act as WordPress's entry points.

declare(strict_types=1);

namespace Acu\Php\Plugins;

use Acu\Php\NameCtx;
use Acu\Php\SourceFile;
use Acu\Php\Sym;
use PhpParser\Node;
use PhpParser\Node\Expr;

/**
 * Finds WordPress actions and filters.
 */
final class WordPress implements Plugin
{
    /** @var array<string, string> The registering functions, and the word each gives the entry. */
    private const HOOKS = ['add_action' => 'action', 'add_filter' => 'filter'];

    /** The registry that collects the entry points. */
    private Registry $reg;

    /**
     * Finds the hooks in every mapped file and function body.
     */
    public function run(Registry $reg, array $options): void
    {
        $this->reg = $reg;
        foreach ($reg->bodies() as [$f, $stmts, $sym, $ctx]) {
            foreach (Registry::expressions($stmts) as $s) {
                if ($s->expr instanceof Expr\FuncCall) {
                    $this->hook($s->expr, $f, $sym, $ctx);
                }
            }
        }
    }

    /**
     * Adds one hook, when a call registers one.
     */
    private function hook(Expr\FuncCall $call, SourceFile $f, ?Sym $sym, NameCtx $ctx): void
    {
        if (!$call->name instanceof Node\Name) {
            return;
        }
        $word = self::HOOKS[strtolower($call->name->getLast())] ?? null;
        if ($word === null) {
            return;
        }
        $hook = Registry::string(Registry::arg($call->args, 0, 'hook_name'), $ctx);
        $callback = Registry::arg($call->args, 1, 'callback');
        if ($hook === null || $callback === null) {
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
        $handler = $this->callback($callback, $sym, $ctx);
        if ($handler === null) {
            $this->reg->miss('WordPress hooks whose callback sits off the map stay out: %d.');
            return;
        }
        $this->reg->add('wordpress', 'message', $word . ' ' . $hook, $handler->id, $sym, $f, $call->getStartLine());
    }

    /**
     * Resolves a callback: `'f'`, `'X::m'`, `[$this, 'm']`, `[X::class, 'm']`
     * or `['X', 'm']`.
     */
    private function callback(Expr $cb, ?Sym $sym, NameCtx $ctx): ?Sym
    {
        $r = $this->reg->r;
        if ($cb instanceof Expr\Array_ && count($cb->items) === 2) {
            $target = $cb->items[0]?->value;
            $method = Registry::string($cb->items[1]?->value);
            if ($method === null) {
                return null;
            }
            if ($target instanceof Expr\Variable && $target->name === 'this') {
                return $r->method($sym?->owner?->fqn, $method);
            }
            $cls = Registry::string($target, $ctx);
            return $cls !== null ? $r->method(ltrim($cls, '\\'), $method) : null;
        }
        $name = Registry::string($cb, $ctx);
        if ($name === null) {
            return null;
        }
        if (str_contains($name, '::')) {
            [$cls, $method] = explode('::', $name, 2);
            return $r->method(ltrim($cls, '\\'), $method);
        }
        return $r->index->functions[strtolower(ltrim($name, '\\'))] ?? null;
    }
}
