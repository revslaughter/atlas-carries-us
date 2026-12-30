<?php

// Parses PHP type declarations and PHPDoc types (unions, nullables,
// generics such as Collection<int, Book>, Book[] and array shapes) into a
// Type, resolving class names through a NameCtx.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Reads one type string and finds the classes it names.
 */
final class TypeParser
{
    /** @var array<string, true> Lower-case words that name no class: PHP's own types and PHPDoc's pseudo-types. */
    private const KEYWORDS = [
        'array' => true, 'list' => true, 'iterable' => true, 'int' => true, 'integer' => true,
        'float' => true, 'double' => true, 'string' => true, 'bool' => true, 'boolean' => true,
        'true' => true, 'false' => true, 'null' => true, 'void' => true, 'never' => true,
        'mixed' => true, 'object' => true, 'callable' => true, 'resource' => true,
        'scalar' => true, 'numeric' => true, 'number' => true, 'array-key' => true,
        'class-string' => true, 'interface-string' => true, 'trait-string' => true,
        'enum-string' => true, 'positive-int' => true, 'negative-int' => true,
        'non-positive-int' => true, 'non-negative-int' => true, 'non-zero-int' => true,
        'non-empty-string' => true, 'non-falsy-string' => true, 'truthy-string' => true,
        'numeric-string' => true, 'literal-string' => true, 'lowercase-string' => true,
        'uppercase-string' => true, 'callable-string' => true, 'non-empty-array' => true,
        'non-empty-list' => true, 'key-of' => true, 'value-of' => true, 'int-mask' => true,
        'int-mask-of' => true, 'never-return' => true, 'never-returns' => true,
        'no-return' => true, 'noreturn' => true, 'closed-resource' => true,
        'open-resource' => true, 'empty' => true, 'non-empty-mixed' => true,
        'callable-array' => true, 'callable-object' => true, 'pure-callable' => true,
        'static' => true, 'self' => true, 'parent' => true, '$this' => true,
    ];

    /** @var array<string, true> Lower-case words that PHP reserves for types, so that no class can take them. */
    private const RESERVED = [
        'array' => true, 'iterable' => true, 'int' => true, 'float' => true, 'string' => true,
        'bool' => true, 'true' => true, 'false' => true, 'null' => true, 'void' => true,
        'never' => true, 'mixed' => true, 'object' => true, 'callable' => true, 'static' => true,
        'self' => true, 'parent' => true,
    ];

    /** @var array<string, true> Lower-case names that hold no value, left out when finding the one class. */
    private const EMPTY = ['null' => true, 'false' => true, 'void' => true, 'never' => true];

    /** @var array<string, true> Lower-case array-like keywords whose last type argument types the elements. */
    private const ITERABLE = [
        'array' => true, 'list' => true, 'iterable' => true, 'non-empty-array' => true,
        'non-empty-list' => true,
    ];

    /** @var list<array{0: string, 1: string}> The tokens of the type: kind and text. */
    private array $toks = [];

    /** The index of the next token. */
    private int $pos = 0;

    /** True while the parser reads a declared type, where only PHP's own words name no class. */
    private bool $isDeclared = false;

    /**
     * Prepares to resolve names in one scope.
     *
     * @param string|null $self The class that `self` names, if any.
     * @param string|null $parent The class that `parent` names, if any.
     * @param array<string, true> $templates Lower-case template names in scope (`@template`), which name no class.
     * @param array<string, true> $known The class-likes of the project, by fully qualified name as declared.
     */
    public function __construct(
        /** The namespace and `use` statements that resolve class names. */
        private NameCtx $ctx,
        /** The class that `self` names, or null. */
        private ?string $self = null,
        /** The class that `parent` names, or null. */
        private ?string $parent = null,
        /** @var array<string, true> The lower-case names that `@template` declares. */
        private array $templates = [],
        /** @var array<string, true> The class-likes of the project, by fully qualified name. */
        private array $known = [],
    ) {
    }

    /**
     * Parses a type that PHP code declares, where `Number` or `Resource` always names a class.
     */
    public function parseDeclared(string $text): Type
    {
        $this->isDeclared = true;
        try {
            return $this->parse($text);
        } finally {
            $this->isDeclared = false;
        }
    }

    /**
     * Parses a PHPDoc type and returns it with its class names resolved.
     */
    public function parse(string $text): Type
    {
        $type = new Type(trim($text));
        $this->toks = self::tokens($type->text);
        $this->pos = 0;
        if ($this->toks === []) {
            return $type;
        }
        $tree = $this->union();
        $names = [];
        $this->collect($tree, $names);
        $type->names = array_values(array_unique($names));
        [$type->single, $type->elem] = $this->value($tree);
        return $type;
    }

    /**
     * Splits a type string into tokens.
     *
     * @return list<array{0: string, 1: string}>
     */
    private static function tokens(string $text): array
    {
        $re = '~\s*(?:(\$this\b)|(\\\\?[A-Za-z_\x80-\xff][A-Za-z0-9_\x80-\xff-]*(?:\\\\[A-Za-z_\x80-\xff][A-Za-z0-9_\x80-\xff]*)*)'
            . '|(\'(?:[^\'\\\\]|\\\\.)*\'|"(?:[^"\\\\]|\\\\.)*")|(-?[0-9][0-9_.]*)|(\$[A-Za-z_][A-Za-z0-9_]*)|(::|\.\.\.|[?|&<>,\[\](){}:=*.]))~A';
        $out = [];
        $offset = 0;
        $len = strlen($text);
        while ($offset < $len) {
            if (preg_match($re, $text, $m, 0, $offset) !== 1 || $m[0] === '') {
                if (trim(substr($text, $offset)) === '') {
                    break;
                }
                $out[] = ['other', $text[$offset]];
                $offset++;
                continue;
            }
            $offset += strlen($m[0]);
            if (($m[1] ?? '') !== '') {
                $out[] = ['name', '$this'];
            } elseif (($m[2] ?? '') !== '') {
                $out[] = ['name', $m[2]];
            } elseif (($m[3] ?? '') !== '' || ($m[4] ?? '') !== '' || ($m[5] ?? '') !== '') {
                $out[] = ['lit', $m[0]];
            } else {
                $out[] = ['punct', $m[6]];
            }
        }
        return $out;
    }

    /**
     * Returns the text of the next token, or an empty string at the end.
     */
    private function peek(int $ahead = 0): string
    {
        return $this->toks[$this->pos + $ahead][1] ?? '';
    }

    /**
     * Parses `A|B|…`.
     *
     * @return array<string, mixed>
     */
    private function union(): array
    {
        $items = [$this->intersection()];
        while ($this->peek() === '|') {
            $this->pos++;
            $items[] = $this->intersection();
        }
        return count($items) === 1 ? $items[0] : ['k' => 'union', 'items' => $items];
    }

    /**
     * Parses `A&B&…`.
     *
     * @return array<string, mixed>
     */
    private function intersection(): array
    {
        $items = [$this->postfix()];
        while ($this->peek() === '&' && $this->peek(1) !== '' && $this->peek(1) !== '...') {
            $this->pos++;
            $items[] = $this->postfix();
        }
        return count($items) === 1 ? $items[0] : ['k' => 'inter', 'items' => $items];
    }

    /**
     * Parses a type followed by any number of `[]`.
     *
     * @return array<string, mixed>
     */
    private function postfix(): array
    {
        $t = $this->atom();
        while ($this->peek() === '[' && $this->peek(1) === ']') {
            $this->pos += 2;
            $t = ['k' => 'array', 'of' => $t];
        }
        return $t;
    }

    /**
     * Parses one type: a name with optional arguments, `?T`, `(T)`, or a literal.
     *
     * @return array<string, mixed>
     */
    private function atom(): array
    {
        $tok = $this->toks[$this->pos] ?? null;
        if ($tok === null) {
            return ['k' => 'other'];
        }
        $this->pos++;
        if ($tok[1] === '?') {
            return ['k' => 'union', 'items' => [$this->atom(), ['k' => 'name', 'n' => 'null', 'args' => []]]];
        }
        if ($tok[1] === '(') {
            $t = $this->union();
            if ($this->peek() === ')') {
                $this->pos++;
                return $t;
            }
            $this->skipTo(')');
            return ['k' => 'other', 'inner' => [$t]];
        }
        if ($tok[0] !== 'name') {
            return ['k' => 'other'];
        }
        $node = ['k' => 'name', 'n' => $tok[1], 'args' => []];
        if ($this->peek() === '<') {
            $this->pos++;
            while ($this->pos < count($this->toks) && $this->peek() !== '>') {
                $node['args'][] = $this->union();
                if ($this->peek() === ',') {
                    $this->pos++;
                } elseif ($this->peek() !== '>') {
                    $this->skipTo('>');
                    break;
                }
            }
            if ($this->peek() === '>') {
                $this->pos++;
            }
        } elseif ($this->peek() === '{') {
            $this->pos++;
            $node['shape'] = $this->shape();
        } elseif ($this->peek() === '(') {
            $this->pos++;
            $node['shape'] = $this->callable();
        } elseif ($this->peek() === '::') {
            $this->pos += 2;
            return ['k' => 'other'];
        }
        return $node;
    }

    /**
     * Parses the inside of `{…}` in an array shape, up to and past its `}`.
     *
     * @return list<array<string, mixed>>
     */
    private function shape(): array
    {
        $out = [];
        while ($this->pos < count($this->toks) && $this->peek() !== '}') {
            if ($this->peek(1) === ':' || ($this->peek(1) === '?' && $this->peek(2) === ':')) {
                $this->pos += $this->peek(1) === ':' ? 2 : 3;
            }
            $out[] = $this->union();
            if ($this->peek() === ',') {
                $this->pos++;
            } elseif ($this->peek() !== '}') {
                $this->skipTo('}');
                break;
            }
        }
        if ($this->peek() === '}') {
            $this->pos++;
        }
        return $out;
    }

    /**
     * Parses the parameters and return type of `callable(…): T`.
     *
     * @return list<array<string, mixed>>
     */
    private function callable(): array
    {
        $out = [];
        while ($this->pos < count($this->toks) && $this->peek() !== ')') {
            $out[] = $this->union();
            while (in_array($this->peek(), ['...', '=', '&'], true) || ($this->toks[$this->pos][0] ?? '') === 'lit') {
                $this->pos++;
            }
            if ($this->peek() === ',') {
                $this->pos++;
            } elseif ($this->peek() !== ')') {
                $this->skipTo(')');
                break;
            }
        }
        if ($this->peek() === ')') {
            $this->pos++;
        }
        if ($this->peek() === ':') {
            $this->pos++;
            $out[] = $this->atom();
        }
        return $out;
    }

    /**
     * Skips tokens up to and past the closing one, minding nested pairs.
     */
    private function skipTo(string $close): void
    {
        $depth = 0;
        $open = ['>' => '<', ')' => '(', '}' => '{', ']' => '['][$close];
        while ($this->pos < count($this->toks)) {
            $t = $this->toks[$this->pos][1];
            $this->pos++;
            if ($t === $open) {
                $depth++;
            } elseif ($t === $close) {
                if ($depth === 0) {
                    return;
                }
                $depth--;
            }
        }
    }

    /**
     * Resolves a name as written to a class, or returns null for a keyword or a template.
     */
    private function resolve(string $name): ?string
    {
        $lower = strtolower(ltrim($name, '\\'));
        if ($lower === 'self') {
            return $this->self;
        }
        if ($lower === 'parent') {
            return $this->parent;
        }
        if (isset(self::RESERVED[$lower]) || $name === '$this') {
            return null;
        }
        if (!$this->isDeclared && (isset($this->templates[$lower]) || (isset(self::KEYWORDS[$lower]) && !$this->means($name)))) {
            return null;
        }
        return $this->ctx->resolveClass($name);
    }

    /**
     * Reports whether a PHPDoc word such as `Number`, which also names a
     * pseudo-type, means a class here: a `use` statement imports it, or its
     * namespace on the map declares it. A word in lower case, such as
     * `resource`, means a class only when the class is spelled that way.
     */
    private function means(string $name): bool
    {
        $class = $this->ctx->resolveClass($name);
        $imported = isset($this->ctx->classes[strtolower($name)]);
        if ($name === strtolower($name)) {
            return $imported ? str_ends_with('\\' . $class, '\\' . $name) : isset($this->known[$class]);
        }
        return $imported || isset($this->known[$class]);
    }

    /**
     * Adds the classes that a parsed type names to a list.
     *
     * @param array<string, mixed> $t
     * @param list<string> $out
     */
    private function collect(array $t, array &$out): void
    {
        if ($t['k'] === 'name') {
            $cls = $this->resolve($t['n']);
            if ($cls !== null && $cls !== '') {
                $out[] = $cls;
            }
        }
        foreach (['items', 'args', 'shape', 'inner'] as $key) {
            foreach ($t[$key] ?? [] as $child) {
                $this->collect($child, $out);
            }
        }
        if (isset($t['of'])) {
            $this->collect($t['of'], $out);
        }
    }

    /**
     * Finds the one class of a value of the type, and the class of its
     * elements, as a pair.
     *
     * @param array<string, mixed> $t
     * @return array{0: ?string, 1: ?string}
     */
    private function value(array $t): array
    {
        $items = $t['k'] === 'union' ? $t['items'] : [$t];
        $kept = [];
        foreach ($items as $item) {
            if ($item['k'] === 'name' && isset(self::EMPTY[strtolower($item['n'])])) {
                continue;
            }
            $kept[] = $item;
        }
        if (count($kept) !== 1) {
            return [null, null];
        }
        $item = $kept[0];
        if ($item['k'] === 'array') {
            return [null, $this->classOf($item['of'])];
        }
        if ($item['k'] !== 'name') {
            return [null, null];
        }
        $lower = strtolower(ltrim($item['n'], '\\'));
        $elem = null;
        $args = $item['args'];
        if ($args !== []) {
            // Generator<TKey, TValue, TSend, TReturn> holds its values second.
            $isGenerator = $lower === 'generator' || str_ends_with($lower, '\\generator');
            $elem = $this->classOf($args[$isGenerator && count($args) > 1 ? 1 : count($args) - 1]);
        }
        if ($lower === 'static' || $lower === '$this') {
            return [Type::RECEIVER, null];
        }
        if (isset(self::ITERABLE[$lower])) {
            return [null, $elem];
        }
        return [$this->resolve($item['n']), $elem];
    }

    /**
     * Returns the class of a plain name type, or null.
     *
     * @param array<string, mixed> $t
     */
    private function classOf(array $t): ?string
    {
        [$single] = $this->value($t);
        return $single === Type::RECEIVER ? null : $single;
    }
}
