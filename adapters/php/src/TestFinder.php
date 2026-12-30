<?php

// Finds the tests in the test files, PHPUnit and Pest alike, and records
// each test against the symbols of the project that its code uses.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Stmt;

/**
 * Maps symbol IDs to the tests that use them.
 */
final class TestFinder
{
    /** @var array<string, array<string, array{name: string, location: array{path: string, line: int}}>> Tests by symbol ID, then by test name. */
    private array $map = [];

    /** The resolver over the project's classes and the test files' own. */
    private Resolver $r;

    /**
     * Prepares to read the test files of a project.
     */
    public function __construct(
        /** The project whose test files the finder reads. */
        private Project $p,
        Index $index,
    ) {
        $this->r = new Resolver($index, true);
    }

    /**
     * Returns the tests of each symbol, sorted.
     *
     * @return array<string, list<array{name: string, location: array{path: string, line: int}}>>
     */
    public function find(): array
    {
        foreach ($this->p->files as $f) {
            if (!$f->isTest) {
                continue;
            }
            $outer = new NameCtx('');
            foreach ($f->stmts as $s) {
                if ($s instanceof Stmt\Namespace_) {
                    $ctx = $this->scope($s->stmts, $s->name?->toString() ?? '');
                    $this->stmts($s->stmts, $f, $ctx, []);
                } else {
                    $this->scopeAdd($s, $outer);
                    $this->stmts([$s], $f, $outer, []);
                }
            }
        }
        $out = [];
        ksort($this->map, SORT_STRING);
        foreach ($this->map as $id => $tests) {
            $list = array_values($tests);
            usort($list, fn ($a, $b) => [$a['location']['path'], $a['location']['line'], $a['name']] <=> [$b['location']['path'], $b['location']['line'], $b['name']]);
            $out[$id] = $list;
        }
        return $out;
    }

    /**
     * Builds the name scope of a namespace block from its `use` statements.
     *
     * @param array<Node> $stmts
     */
    private function scope(array $stmts, string $ns): NameCtx
    {
        $ctx = new NameCtx($ns);
        foreach ($stmts as $s) {
            $this->scopeAdd($s, $ctx);
        }
        return $ctx;
    }

    /**
     * Adds the names of one `use` statement to a scope.
     */
    private function scopeAdd(Node $s, NameCtx $ctx): void
    {
        if ($s instanceof Stmt\Use_ && $s->type === Stmt\Use_::TYPE_NORMAL) {
            foreach ($s->uses as $u) {
                $ctx->classes[strtolower($u->getAlias()->toString())] = $u->name->toString();
            }
        }
    }

    /**
     * Finds the tests among statements: test classes, and Pest calls.
     *
     * @param array<Node> $stmts
     * @param list<string> $describe The texts of the `describe` blocks around them.
     */
    private function stmts(array $stmts, SourceFile $f, NameCtx $ctx, array $describe): void
    {
        foreach ($stmts as $s) {
            if ($s instanceof Stmt\Class_ && $s->name !== null) {
                $this->testClass($s, $f, $ctx);
            } elseif ($s instanceof Stmt\Expression) {
                $call = self::pestCall($s->expr);
                if ($call !== null) {
                    $this->pest($call, $f, $ctx, $describe);
                }
            }
        }
    }

    /**
     * Records the test methods of a PHPUnit test class.
     */
    private function testClass(Stmt\Class_ $cls, SourceFile $f, NameCtx $ctx): void
    {
        $fqn = $ctx->ns === '' ? $cls->name->toString() : $ctx->ns . '\\' . $cls->name->toString();
        // A second class of the same name gives no type to `$this`.
        $sym = $this->r->cls($fqn);
        $sym = $sym?->node === $cls ? $sym : null;
        foreach ($cls->getMethods() as $m) {
            if (!self::isTest($m) || $m->stmts === null) {
                continue;
            }
            $method = $sym?->methods[strtolower($m->name->toString())] ?? null;
            $this->record($fqn . '::' . $m->name->toString(), $f, $m->getStartLine(), $m->stmts, $ctx, $method);
        }
    }

    /**
     * Reports whether a method counts as a PHPUnit test.
     */
    private static function isTest(Stmt\ClassMethod $m): bool
    {
        if (!$m->isPublic()) {
            return false;
        }
        if (str_starts_with(strtolower($m->name->toString()), 'test')) {
            return true;
        }
        $doc = $m->getDocComment();
        if ($doc !== null && (new DocBlock($doc->getText()))->has('test')) {
            return true;
        }
        foreach ($m->attrGroups as $g) {
            foreach ($g->attrs as $a) {
                $name = strtolower($a->name->toString());
                if ($name === 'test' || str_ends_with($name, '\\test')) {
                    return true;
                }
            }
        }
        return false;
    }

    /**
     * Returns the Pest call at the base of an expression such as
     * `it('…', fn () => …)->with([…])`, or null.
     */
    private static function pestCall(Expr $e): ?Expr\FuncCall
    {
        while ($e instanceof Expr\MethodCall) {
            $e = $e->var;
        }
        if (!$e instanceof Expr\FuncCall || !$e->name instanceof Node\Name) {
            return null;
        }
        $name = strtolower($e->name->getLast());
        return in_array($name, ['it', 'test', 'describe'], true) ? $e : null;
    }

    /**
     * Records one Pest test, or the tests inside a `describe` block.
     *
     * @param list<string> $describe
     */
    private function pest(Expr\FuncCall $call, SourceFile $f, NameCtx $ctx, array $describe): void
    {
        $args = $call->args;
        $text = isset($args[0]) && $args[0] instanceof Node\Arg && $args[0]->value instanceof Node\Scalar\String_ ? $args[0]->value->value : null;
        $fn = isset($args[1]) && $args[1] instanceof Node\Arg ? $args[1]->value : null;
        if ($text === null) {
            return;
        }
        $kind = strtolower($call->name->getLast());
        if ($kind === 'describe') {
            if ($fn instanceof Expr\Closure) {
                $this->stmts($fn->stmts, $f, $ctx, [...$describe, $text]);
            }
            return;
        }
        $name = $f->path . '::' . implode('', array_map(fn ($d) => $d . ' › ', $describe)) . ($kind === 'it' ? 'it ' : '') . $text;
        $body = match (true) {
            $fn instanceof Expr\Closure => $fn->stmts,
            $fn instanceof Expr\ArrowFunction => [$fn->expr],
            default => [],
        };
        $this->record($name, $f, $call->getStartLine(), $body, $ctx);
    }

    /**
     * Records a test against each symbol of the project that its body uses.
     *
     * @param array<Node> $stmts
     * @param Sym|null $method The test method, whose class types `$this`.
     */
    private function record(string $name, SourceFile $f, int $line, array $stmts, NameCtx $ctx, ?Sym $method = null): void
    {
        $index = $this->r->index;
        $types = $method !== null ? $index->types($method) : new TypeParser($ctx, known: $index->declared);
        $body = new Body($this->r, array_values($stmts), $method?->params ?? [], $method?->owner, $f, $types);
        foreach ($body->uses() as $sym) {
            if ($sym->file->isTest) {
                continue;
            }
            $this->map[$sym->id][$name] = ['name' => $name, 'location' => ['path' => $f->path, 'line' => $line]];
        }
    }
}
