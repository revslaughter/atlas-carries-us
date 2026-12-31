<?php

// The entry-point plugins of the PHP adapter: the list of known names, the
// run of the ones a request asks for, and what they share: places to look,
// IDs, and small readers of literal values.

declare(strict_types=1);

namespace Acu\Php\Plugins;

use Acu\Php\Index;
use Acu\Php\NameCtx;
use Acu\Php\Project;
use Acu\Php\Resolver;
use Acu\Php\SourceFile;
use Acu\Php\Sym;
use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Scalar;
use PhpParser\Node\Stmt;

/**
 * Runs the plugins that a request names and collects their entry points.
 */
final class Registry
{
    /** @var array<string, class-string<Plugin>> The known plugins, by name, sorted. */
    public const KNOWN = [
        'laravel' => Laravel::class,
        'symfony' => Symfony::class,
        'wordpress' => WordPress::class,
    ];

    /** @var list<array<string, mixed>> The entry points found so far. */
    private array $entries = [];

    /** @var array<string, int> Counts of registrations that stay out, by the note that explains them. */
    private array $missed = [];

    /** @var list<string> Notes for the output, filled by run(). */
    public array $notes = [];

    /**
     * Prepares to run plugins over a project.
     */
    public function __construct(
        /** The project that the plugins read. */
        public Project $p,
        /** The resolver that finds the symbols the plugins name. */
        public Resolver $r,
    ) {
    }

    /**
     * Fails on a plugin name that the adapter does not know.
     *
     * @param list<string> $names
     */
    public static function check(array $names): void
    {
        foreach ($names as $name) {
            if (!isset(self::KNOWN[$name])) {
                throw new UnknownPlugin(sprintf('the entry-point plugin "%s" is not one of the PHP adapter\'s: %s', $name, implode(', ', array_keys(self::KNOWN))));
            }
        }
    }

    /**
     * Runs the plugins and returns their entry points, sorted by ID.
     *
     * @param array<string, array<string, mixed>> $wanted The plugins, with their options.
     * @return list<array<string, mixed>>
     */
    public function run(array $wanted): array
    {
        ksort($wanted, SORT_STRING);
        foreach ($wanted as $name => $options) {
            $class = self::KNOWN[$name];
            (new $class())->run($this, $options);
        }
        ksort($this->missed, SORT_STRING);
        foreach ($this->missed as $note => $n) {
            $this->notes[] = sprintf($note, $n);
        }
        usort($this->entries, fn ($a, $b) => [$a['id'], $a['registeredAt']['path'], $a['registeredAt']['line']] <=> [$b['id'], $b['registeredAt']['path'], $b['registeredAt']['line']]);
        $seen = [];
        foreach ($this->entries as $i => $e) {
            if (isset($seen[$e['id']])) {
                $this->entries[$i]['id'] .= '@' . $e['registeredAt']['path'] . ':' . $e['registeredAt']['line'];
            }
            $seen[$e['id']] = true;
        }
        usort($this->entries, fn ($a, $b) => strcmp($a['id'], $b['id']));
        return $this->entries;
    }

    /**
     * Counts one registration that stays out; the note holds `%d` for the count.
     */
    public function miss(string $note): void
    {
        $this->missed[$note] = ($this->missed[$note] ?? 0) + 1;
    }

    /**
     * Adds one entry point.
     *
     * @param string $kind http, cli or message.
     * @param array<string, string> $extra Fields such as method and path.
     */
    public function add(string $plugin, string $kind, string $name, string $handler, ?Sym $registrar, SourceFile $f, int $line, array $extra = [], bool $inline = false): void
    {
        $e = ['id' => $kind . ':' . $name, 'kind' => $kind, 'name' => $name];
        foreach ($extra as $k => $v) {
            $e[$k] = $v;
        }
        $e['handler'] = $handler;
        if ($inline) {
            $e['inline'] = true;
        }
        if ($registrar !== null) {
            $e['registrar'] = $registrar->id;
        }
        $e['registeredAt'] = ['path' => $f->path, 'line' => $line];
        $e['plugin'] = $plugin;
        $this->entries[] = $e;
    }

    /**
     * Returns every mapped file's code, as pairs of the statements and the
     * symbol that encloses them: the file's own statements with no symbol,
     * and each function and method body with its symbol.
     *
     * @return list<array{0: SourceFile, 1: array<Node>, 2: ?Sym, 3: NameCtx}>
     */
    public function bodies(): array
    {
        $out = [];
        foreach ($this->r->index->files as $f) {
            $out[] = [$f, self::topLevel($f), null, $f->ctx ?? new NameCtx('')];
        }
        foreach ($this->r->index->syms as $s) {
            if (($s->node instanceof Stmt\ClassMethod || $s->node instanceof Stmt\Function_) && $s->node->stmts !== null) {
                $out[] = [$s->file, $s->node->stmts, $s, $s->ctx];
            }
        }
        return $out;
    }

    /**
     * Returns the statements of a file outside functions and classes, with
     * those inside its namespace blocks.
     *
     * @return list<Node>
     */
    public static function topLevel(SourceFile $f): array
    {
        $out = [];
        foreach ($f->stmts as $s) {
            foreach ($s instanceof Stmt\Namespace_ ? $s->stmts : [$s] as $inner) {
                $out[] = $inner;
            }
        }
        return $out;
    }

    /**
     * Returns the statements of a list, with the statements inside `if`,
     * `foreach` and plain blocks, in source order.
     *
     * @param array<Node> $stmts
     * @return list<Stmt\Expression>
     */
    public static function expressions(array $stmts): array
    {
        $out = [];
        foreach ($stmts as $s) {
            if ($s instanceof Stmt\Expression) {
                $out[] = $s;
            } elseif ($s instanceof Stmt\If_) {
                $out = [...$out, ...self::expressions($s->stmts)];
                foreach ($s->elseifs as $e) {
                    $out = [...$out, ...self::expressions($e->stmts)];
                }
                if ($s->else !== null) {
                    $out = [...$out, ...self::expressions($s->else->stmts)];
                }
            } elseif ($s instanceof Stmt\Foreach_ || $s instanceof Stmt\Block || $s instanceof Stmt\TryCatch) {
                $out = [...$out, ...self::expressions($s->stmts)];
            }
        }
        return $out;
    }

    /**
     * Returns the value of a literal string, or of a concatenation of
     * literal strings, `__NAMESPACE__`, `__CLASS__` and `X::class`, or null.
     *
     * @param Sym|null $cls The class around the code, which `__CLASS__` and `self` name.
     */
    public static function string(?Expr $e, ?NameCtx $ctx = null, ?Sym $cls = null): ?string
    {
        if ($e instanceof Scalar\String_) {
            return $e->value;
        }
        if ($e instanceof Scalar\MagicConst\Namespace_) {
            return $ctx?->ns;
        }
        if ($e instanceof Scalar\MagicConst\Class_) {
            return $cls?->fqn;
        }
        if ($e instanceof Expr\BinaryOp\Concat) {
            $l = self::string($e->left, $ctx, $cls);
            $r = self::string($e->right, $ctx, $cls);
            return $l !== null && $r !== null ? $l . $r : null;
        }
        return self::classConst($e, $cls);
    }

    /**
     * Returns the class that `X::class` names, or null.
     *
     * @param Sym|null $cls The class around the code, for `self`, `static`, `parent` and `$this`.
     */
    public static function classConst(?Expr $e, ?Sym $cls = null): ?string
    {
        if (!$e instanceof Expr\ClassConstFetch || !$e->name instanceof Node\Identifier || strtolower($e->name->toString()) !== 'class') {
            return null;
        }
        if ($e->class instanceof Node\Name) {
            return Index::className($e->class, $cls);
        }
        return self::isThis($e->class) ? $cls?->fqn : null;
    }

    /**
     * Reports whether an expression is `$this`.
     */
    public static function isThis(?Node $e): bool
    {
        return $e instanceof Expr\Variable && $e->name === 'this';
    }

    /**
     * Returns the HTTP methods that an argument lists, in upper case, and
     * whether it holds one that the reader cannot tell. It reads literal
     * strings and the constants `Request::METHOD_X` of Symfony and Laravel.
     *
     * @return array{0: list<string>, 1: bool}
     */
    public static function httpMethods(?Expr $e): array
    {
        $out = [];
        $unread = false;
        foreach ($e instanceof Expr\Array_ ? $e->items : [$e] as $item) {
            $value = $item instanceof Node\ArrayItem ? $item->value : $item;
            $method = self::string($value);
            if ($value instanceof Expr\ClassConstFetch && $value->class instanceof Node\Name && $value->name instanceof Node\Identifier
                && strtolower($value->class->getLast()) === 'request' && str_starts_with($value->name->toString(), 'METHOD_')) {
                $method = substr($value->name->toString(), strlen('METHOD_'));
            }
            if ($method !== null) {
                $out[] = strtoupper($method);
            } elseif ($value !== null && !self::isNull($value)) {
                $unread = true;
            }
        }
        return [$out, $unread];
    }

    /**
     * Reports whether an expression is the literal `null`.
     */
    private static function isNull(Expr $e): bool
    {
        return $e instanceof Expr\ConstFetch && strtolower($e->name->toString()) === 'null';
    }

    /**
     * Returns the literal strings of an array, or of one string, or null.
     *
     * @return list<string>|null
     */
    public static function strings(?Expr $e): ?array
    {
        if ($e instanceof Expr\Array_) {
            $out = [];
            foreach ($e->items as $item) {
                $s = $item !== null ? self::string($item->value) : null;
                if ($s === null) {
                    return null;
                }
                $out[] = $s;
            }
            return $out;
        }
        $s = self::string($e);
        return $s !== null ? [$s] : null;
    }

    /**
     * Returns the value of an argument by name, else by position.
     *
     * @param array<Node\Arg|Node\VariadicPlaceholder> $args
     */
    public static function arg(array $args, int $pos, string $name): ?Expr
    {
        foreach ($args as $a) {
            if ($a instanceof Node\Arg && $a->name !== null && $a->name->toString() === $name) {
                return $a->value;
            }
        }
        $i = 0;
        foreach ($args as $a) {
            if (!$a instanceof Node\Arg || $a->name !== null) {
                continue;
            }
            if ($i === $pos) {
                return $a->value;
            }
            $i++;
        }
        return null;
    }

    /**
     * Joins path parts into one path with a leading slash.
     *
     * @param list<string> $parts
     */
    public static function join(array $parts): string
    {
        $segs = [];
        foreach ($parts as $p) {
            $p = trim($p, '/');
            if ($p !== '') {
                $segs[] = $p;
            }
        }
        return '/' . implode('/', $segs);
    }
}
