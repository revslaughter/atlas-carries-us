<?php

// Reads the code of one function or method: it tracks the classes that
// its variables hold, without regard to the order of statements, and
// resolves each call to the function or method it reaches.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Stmt;

/**
 * Resolves the calls and the class names in one body of code.
 */
final class Body
{
    /** A call that reaches code on the map. */
    public const MAP = 'map';

    /** A call that reaches code that the project does not hold: `vendor/`, PHP itself. */
    public const OUTSIDE = 'outside';

    /** A call on a value whose type the resolver cannot tell. */
    public const UNKNOWN = 'unknown';

    /** @var array<string, list<array{0: string, 1: mixed}>> What each variable receives: an expression, an element of one, or a type. */
    private array $facts = [];

    /** @var array<string, array{0: ?string, 1: ?string}> Types that a `@var` tag gives a variable. */
    private array $strong = [];

    /** The type of a variable whose values the solver has not worked out yet. */
    private const PENDING = ['', ''];

    /** @var array<string, array{0: ?string, 1: ?string}|null>|null The type of each variable in `facts`, once solve() ran. */
    private ?array $solved = null;

    /**
     * Prepares to read a body of code.
     *
     * @param list<Node> $stmts The statements of the body.
     * @param list<Param> $params The parameters of the function around it.
     * @param Sym|null $cls The class whose `$this`, `self` and `static` the code means.
     */
    public function __construct(
        /** The resolver that types the values and finds members. */
        private Resolver $r,
        /** @var array<Node> The statements of the body. */
        private array $stmts,
        array $params,
        /** The class whose `$this`, `self` and `static` the code means. */
        private ?Sym $cls,
        /** The file that holds the code. */
        private SourceFile $file,
        /** The parser of the types that PHPDoc tags name. */
        private TypeParser $types,
    ) {
        foreach ($params as $p) {
            $t = $p->valueType();
            $this->facts[ltrim($p->name, '$')][] = ['type', $t !== null && ($t->single !== null || $t->elem !== null) ? [$this->self($t->single), $t->elem] : null];
        }
        Walk::nodes($stmts, fn (Node $n) => $this->learn($n));
    }

    /**
     * Records what one node tells about the types of variables.
     */
    private function learn(Node $n): void
    {
        if ($n instanceof Stmt && $n->getDocComment() !== null) {
            $this->varTags($n);
        }
        if ($n instanceof Expr\Assign || $n instanceof Expr\AssignRef) {
            if ($n->var instanceof Expr\Variable && is_string($n->var->name)) {
                if (!self::isNull($n->expr)) {
                    $this->facts[$n->var->name][] = ['expr', $n->expr];
                }
            } else {
                $this->destructure($n->var);
            }
        } elseif ($n instanceof Stmt\Foreach_) {
            if ($n->valueVar instanceof Expr\Variable && is_string($n->valueVar->name)) {
                $this->facts[$n->valueVar->name][] = ['elem', $n->expr];
            } else {
                $this->destructure($n->valueVar);
            }
            if ($n->keyVar instanceof Expr\Variable && is_string($n->keyVar->name)) {
                $this->facts[$n->keyVar->name][] = ['type', null];
            }
        } elseif ($n instanceof Stmt\Catch_ && $n->var !== null && is_string($n->var->name)) {
            $t = count($n->types) === 1 ? Index::className($n->types[0], $this->cls) : null;
            $this->facts[$n->var->name][] = ['type', $t !== null ? [$t, null] : null];
        } elseif ($n instanceof Expr\Closure || $n instanceof Expr\ArrowFunction) {
            foreach ($n->params as $p) {
                if ($p->var instanceof Expr\Variable && is_string($p->var->name)) {
                    $t = $p->type !== null ? $this->types->parseDeclared($this->file->text($p->type)) : null;
                    $this->facts[$p->var->name][] = ['type', $t !== null && $t->single !== null ? [$this->self($t->single), $t->elem] : null];
                }
            }
        } elseif ($n instanceof Stmt\Static_ || $n instanceof Stmt\Global_) {
            foreach ($n->vars as $v) {
                $var = $v instanceof Node\StaticVar ? $v->var : $v;
                if ($var instanceof Expr\Variable && is_string($var->name)) {
                    $this->facts[$var->name][] = ['type', null];
                }
            }
        }
    }

    /**
     * Records a value of unknown type for each variable that a pattern
     * such as `[$x, [$y]]` or `list($x)` fills.
     */
    private function destructure(Expr $target): void
    {
        if (!$target instanceof Expr\List_ && !$target instanceof Expr\Array_) {
            return;
        }
        foreach ($target->items as $item) {
            if ($item?->value instanceof Expr\Variable && is_string($item->value->name)) {
                $this->facts[$item->value->name][] = ['type', null];
            } elseif ($item !== null) {
                $this->destructure($item->value);
            }
        }
    }

    /**
     * Reads `@var Type $x` tags in the doc comment of a statement.
     */
    private function varTags(Stmt $n): void
    {
        $doc = new DocBlock($n->getDocComment()->getText());
        foreach ($doc->all('var') as $body) {
            $v = DocBlock::typedName($body);
            if ($v['type'] === '') {
                continue;
            }
            $name = ltrim($v['name'], '$');
            if ($name === '' && $n instanceof Stmt\Expression && $n->expr instanceof Expr\Assign
                && $n->expr->var instanceof Expr\Variable && is_string($n->expr->var->name)) {
                $name = $n->expr->var->name;
            }
            if ($name === '') {
                continue;
            }
            $t = $this->types->parse($v['type']);
            $this->strong[$name] = [$this->self($t->single), $t->elem];
        }
    }

    /**
     * Reports whether an expression is the literal `null`.
     */
    private static function isNull(Expr $e): bool
    {
        return $e instanceof Expr\ConstFetch && strtolower($e->name->toString()) === 'null';
    }

    /**
     * Replaces the marker for `static` with the class of the code.
     */
    private function self(?string $cls): ?string
    {
        return $cls === Type::RECEIVER ? $this->cls?->fqn : $cls;
    }

    /**
     * Returns the type of a variable, or null when its values disagree or
     * one of them has no known type.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    public function variable(string $name): ?array
    {
        if ($name === 'this') {
            return $this->cls !== null ? [$this->cls->fqn, null] : null;
        }
        if (isset($this->strong[$name])) {
            return $this->strong[$name];
        }
        if (!isset($this->facts[$name])) {
            return null;
        }
        if ($this->solved === null) {
            $this->solve();
        }
        return $this->solved[$name];
    }

    /**
     * Works out the types of all variables. Each starts as pending and
     * takes the type that its values agree on; a value that depends on a
     * pending variable waits for a later round. So `$q = $q->where()`
     * counts with the type that the other values give `$q`. A type changes
     * twice at most, from pending to known to unknown, so the rounds end.
     */
    private function solve(): void
    {
        $this->solved = array_fill_keys(array_keys($this->facts), self::PENDING);
        do {
            $changed = false;
            foreach ($this->facts as $name => $facts) {
                $type = $this->solved[$name];
                foreach ($facts as [$kind, $value]) {
                    if ($type === null) {
                        break;
                    }
                    $type = self::join($type, match ($kind) {
                        'expr' => $this->type($value),
                        'elem' => $this->elementOf($value),
                        default => $value,
                    });
                }
                if ($type !== $this->solved[$name]) {
                    $this->solved[$name] = $type;
                    $changed = true;
                }
            }
        } while ($changed);
        foreach ($this->solved as $name => $type) {
            if ($type === self::PENDING) {
                $this->solved[$name] = null;
            }
        }
    }

    /**
     * Returns the type that two values agree on: the other one when one is
     * pending, and null when they differ or one has no known type.
     *
     * @param array{0: ?string, 1: ?string}|null $a
     * @param array{0: ?string, 1: ?string}|null $b
     * @return array{0: ?string, 1: ?string}|null
     */
    private static function join(?array $a, ?array $b): ?array
    {
        if ($a === null || $b === null || $a === [null, null] || $b === [null, null]) {
            return null;
        }
        if ($a === self::PENDING) {
            return $b;
        }
        if ($b === self::PENDING) {
            return $a;
        }
        return strcasecmp((string) $a[0], (string) $b[0]) === 0 && strcasecmp((string) $a[1], (string) $b[1]) === 0 ? $a : null;
    }

    /**
     * Returns the type of the elements of an iterated expression.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    private function elementOf(Expr $e): ?array
    {
        $t = $this->type($e);
        if ($t === self::PENDING) {
            return $t;
        }
        return $t !== null && $t[1] !== null ? [$t[1], null] : null;
    }

    /**
     * Returns the type of an expression's value as a pair of its class and
     * the class of its elements, or null.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    public function type(Expr $e): ?array
    {
        if ($e instanceof Expr\Variable) {
            return is_string($e->name) ? $this->variable($e->name) : null;
        }
        if ($e instanceof Expr\New_) {
            return $e->class instanceof Node\Name ? [Index::className($e->class, $this->cls), null] : null;
        }
        if ($e instanceof Expr\Clone_) {
            return $this->type($e->expr);
        }
        if ($e instanceof Expr\Assign || $e instanceof Expr\AssignRef) {
            return $this->type($e->expr);
        }
        if ($e instanceof Expr\Ternary) {
            return $this->merge($e->if !== null ? $e->if : $e->cond, $e->else);
        }
        if ($e instanceof Expr\BinaryOp\Coalesce) {
            return $this->merge($e->left, $e->right);
        }
        if ($e instanceof Expr\CallLike && $e->isFirstClassCallable()) {
            return null;
        }
        if ($e instanceof Expr\MethodCall || $e instanceof Expr\NullsafeMethodCall) {
            if (!$e->name instanceof Node\Identifier) {
                return null;
            }
            $made = $this->made($e);
            if ($made !== null) {
                return [$made, null];
            }
            $recv = $this->type($e->var);
            if ($recv === self::PENDING) {
                return $recv;
            }
            if ($recv === null || $recv[0] === null) {
                return null;
            }
            return $this->result($this->r->method($recv[0], $e->name->toString()), $recv[0]);
        }
        if ($e instanceof Expr\StaticCall) {
            if (!$e->class instanceof Node\Name || !$e->name instanceof Node\Identifier) {
                return null;
            }
            $made = $this->made($e);
            if ($made !== null) {
                return [$made, null];
            }
            $cls = Index::className($e->class, $this->cls);
            $facade = $this->r->cls($cls)?->facadeTarget;
            if ($facade !== null) {
                return $this->result($this->r->method($facade, $e->name->toString()), $facade);
            }
            // A call through self, static or parent keeps the class of the caller.
            return $this->result($this->r->method($cls, $e->name->toString()), $e->class->isSpecialClassName() ? $this->cls?->fqn : $cls);
        }
        if ($e instanceof Expr\FuncCall) {
            $made = $this->made($e);
            if ($made !== null) {
                return [$made, null];
            }
            $fn = $this->function($e);
            return $fn !== null ? $this->result($fn, null) : null;
        }
        if ($e instanceof Expr\PropertyFetch || $e instanceof Expr\NullsafePropertyFetch) {
            if (!$e->name instanceof Node\Identifier) {
                return null;
            }
            $recv = $this->type($e->var);
            if ($recv === self::PENDING) {
                return $recv;
            }
            $prop = $recv !== null ? $this->r->property($recv[0], $e->name->toString()) : null;
            return $prop !== null ? $this->r->propertyType($prop) : null;
        }
        if ($e instanceof Expr\StaticPropertyFetch) {
            if (!$e->class instanceof Node\Name || !$e->name instanceof Node\VarLikeIdentifier) {
                return null;
            }
            $prop = $this->r->property(Index::className($e->class, $this->cls), $e->name->toString());
            return $prop !== null ? $this->r->propertyType($prop) : null;
        }
        if ($e instanceof Expr\ClassConstFetch) {
            if (!$e->class instanceof Node\Name || !$e->name instanceof Node\Identifier) {
                return null;
            }
            $cls = Index::className($e->class, $this->cls);
            $c = $this->r->constant($cls, $e->name->toString());
            return $c !== null && $c->languageKind === 'enum case' ? [$c->owner?->fqn, null] : null;
        }
        if ($e instanceof Expr\ArrayDimFetch) {
            return $this->elementOf($e->var);
        }
        return null;
    }

    /**
     * Returns the type that two branches agree on, ignoring a literal `null`.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    private function merge(Expr $a, Expr $b): ?array
    {
        if (self::isNull($a)) {
            return $this->type($b);
        }
        if (self::isNull($b)) {
            return $this->type($a);
        }
        return self::join($this->type($a), $this->type($b));
    }

    /**
     * Returns the type of a call's value from a callable's return type.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    private function result(?Sym $fn, ?string $receiver): ?array
    {
        $t = $fn?->resultType();
        if ($t === null || ($t->single === null && $t->elem === null)) {
            return null;
        }
        return [$t->single === Type::RECEIVER ? $receiver : $t->single, $t->elem];
    }

    /**
     * Returns the class that Laravel's container makes in `app(X::class)`,
     * `resolve(X::class)`, `app()->make(X::class)` or `App::make(X::class)`.
     */
    private function made(Expr $e): ?string
    {
        $arg = $e->args[0] ?? null;
        if (!$arg instanceof Node\Arg || !$arg->value instanceof Expr\ClassConstFetch
            || !$arg->value->class instanceof Node\Name || !$arg->value->name instanceof Node\Identifier
            || strtolower($arg->value->name->toString()) !== 'class') {
            return null;
        }
        $target = Index::className($arg->value->class, $this->cls);
        if ($e instanceof Expr\FuncCall && $e->name instanceof Node\Name) {
            return in_array(strtolower($e->name->getLast()), ['app', 'resolve'], true) && $this->function($e) === null ? $target : null;
        }
        $name = $e instanceof Expr\MethodCall || $e instanceof Expr\StaticCall ? $e->name : null;
        if (!$name instanceof Node\Identifier || !in_array(strtolower($name->toString()), ['make', 'makewith'], true)) {
            return null;
        }
        if ($e instanceof Expr\StaticCall && $e->class instanceof Node\Name) {
            $cls = strtolower($e->class->toString());
            return in_array($cls, ['app', 'illuminate\support\facades\app'], true) ? $target : null;
        }
        if ($e instanceof Expr\MethodCall) {
            $v = $e->var;
            if ($v instanceof Expr\FuncCall && $v->name instanceof Node\Name && strtolower($v->name->getLast()) === 'app' && $v->args === []) {
                return $target;
            }
            if ($v instanceof Expr\PropertyFetch && $v->name instanceof Node\Identifier && $v->name->toString() === 'app') {
                return $target;
            }
        }
        return null;
    }

    /**
     * Returns the project function that a call names, if any.
     */
    public function function(Expr\FuncCall $call): ?Sym
    {
        return $call->name instanceof Node\Name ? $this->r->function($call->name) : null;
    }

    /**
     * Resolves every call in the body. Each result holds the target (or
     * null), the category, the confidence and the line.
     *
     * @return list<array{target: ?Sym, category: string, confidence: string, line: int}>
     */
    public function calls(): array
    {
        $out = [];
        Walk::nodes($this->stmts, function (Node $n) use (&$out): void {
            $hit = $this->call($n);
            if ($hit !== null) {
                $hit['line'] = $n->getStartLine();
                $out[] = $hit;
            }
        });
        return $out;
    }

    /**
     * Resolves one node when it makes a call.
     *
     * @return array{target: ?Sym, category: string, confidence: string}|null
     */
    private function call(Node $n): ?array
    {
        $exact = fn (?Sym $m, string $miss = self::OUTSIDE) => $m !== null
            ? ['target' => $m, 'category' => self::MAP, 'confidence' => $m->magic ? 'heuristic' : 'exact']
            : ['target' => null, 'category' => $miss, 'confidence' => 'exact'];
        // A member that a class of the map lacks sits outside the project
        // when the class extends outside code; else nothing declares it.
        $member = fn (?string $cls, string $name) => $exact(
            $this->r->method($cls, $name),
            ($c = $this->r->cls($cls)) === null || $this->r->leavesProject($c) ? self::OUTSIDE : self::UNKNOWN,
        );
        if ($n instanceof Expr\FuncCall) {
            if (!$n->name instanceof Node\Name) {
                return ['target' => null, 'category' => self::UNKNOWN, 'confidence' => 'exact'];
            }
            return $exact($this->function($n));
        }
        if ($n instanceof Expr\MethodCall || $n instanceof Expr\NullsafeMethodCall) {
            if (!$n->name instanceof Node\Identifier) {
                return ['target' => null, 'category' => self::UNKNOWN, 'confidence' => 'exact'];
            }
            $recv = $this->type($n->var);
            if ($recv === null || $recv[0] === null) {
                return ['target' => null, 'category' => self::UNKNOWN, 'confidence' => 'exact'];
            }
            return $member($recv[0], $n->name->toString());
        }
        if ($n instanceof Expr\StaticCall) {
            if (!$n->class instanceof Node\Name || !$n->name instanceof Node\Identifier) {
                return ['target' => null, 'category' => self::UNKNOWN, 'confidence' => 'exact'];
            }
            $cls = Index::className($n->class, $this->cls);
            $facade = $this->r->cls($cls)?->facadeTarget;
            if ($facade !== null) {
                $m = $this->r->method($facade, $n->name->toString());
                if ($m !== null) {
                    return ['target' => $m, 'category' => self::MAP, 'confidence' => 'heuristic'];
                }
            }
            return $member($cls, $n->name->toString());
        }
        if ($n instanceof Expr\New_) {
            if ($n->class instanceof Stmt\Class_) {
                return null;
            }
            if (!$n->class instanceof Node\Name) {
                return ['target' => null, 'category' => self::UNKNOWN, 'confidence' => 'exact'];
            }
            $cls = Index::className($n->class, $this->cls);
            $ctor = $this->r->constructor($cls);
            if ($ctor !== null) {
                return $exact($ctor);
            }
            return ['target' => null, 'category' => $this->r->cls($cls) !== null ? self::MAP : self::OUTSIDE, 'confidence' => 'exact'];
        }
        return null;
    }

    /**
     * Returns the symbols that the body names: the targets of its calls, and
     * the classes that it names in `new`, `X::`, `instanceof` and types.
     *
     * @return list<Sym>
     */
    public function uses(): array
    {
        $out = [];
        foreach ($this->calls() as $c) {
            if ($c['target'] !== null) {
                $out[] = $c['target'];
            }
        }
        Walk::nodes($this->stmts, function (Node $n) use (&$out): void {
            $name = null;
            if (($n instanceof Expr\New_ || $n instanceof Expr\StaticCall || $n instanceof Expr\ClassConstFetch
                || $n instanceof Expr\StaticPropertyFetch || $n instanceof Expr\Instanceof_) && $n->class instanceof Node\Name) {
                $name = Index::className($n->class, $this->cls);
            }
            if ($n instanceof Node\Param && $n->type !== null) {
                foreach ($this->types->parseDeclared($this->file->text($n->type))->names as $t) {
                    $c = $this->r->cls($t);
                    if ($c !== null) {
                        $out[] = $c;
                    }
                }
            }
            $c = $this->r->cls($name);
            if ($c !== null) {
                $out[] = $c;
            }
            if ($n instanceof Expr\ClassConstFetch && $c !== null && $n->name instanceof Node\Identifier) {
                $k = $this->r->constant($c->fqn, $n->name->toString());
                if ($k !== null) {
                    $out[] = $k;
                }
            }
        });
        return $out;
    }
}
