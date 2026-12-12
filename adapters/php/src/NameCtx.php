<?php

// The names that one namespace block of a file brings into scope: its
// namespace and its use statements. PHPDoc types and doc links resolve
// through it, as PHP resolves class names.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Resolves a class, function or constant name as written in one namespace
 * block to its fully qualified name, by PHP's rules for `use`.
 */
final class NameCtx
{
    /** The namespace of the block, without a leading backslash; empty for the global namespace. */
    public string $ns;

    /** @var array<string, string> Class aliases, keyed by lower-case alias, to fully qualified names. */
    public array $classes = [];

    /** @var array<string, string> Function aliases, keyed by lower-case alias. */
    public array $functions = [];

    /** @var array<string, string> Constant aliases, keyed by alias. */
    public array $constants = [];

    /**
     * Starts the scope of one namespace block.
     */
    public function __construct(string $ns)
    {
        $this->ns = $ns;
    }

    /**
     * Returns the fully qualified name of a class name as written, without a
     * leading backslash. It leaves `self`, `static` and `parent` to the caller.
     */
    public function resolveClass(string $name): string
    {
        if ($name === '') {
            return '';
        }
        if ($name[0] === '\\') {
            return substr($name, 1);
        }
        $parts = explode('\\', $name, 2);
        $first = strtolower($parts[0]);
        if ($first === 'namespace' && isset($parts[1])) {
            return $this->qualify($parts[1]);
        }
        if (isset($this->classes[$first])) {
            return $this->classes[$first] . (isset($parts[1]) ? '\\' . $parts[1] : '');
        }
        return $this->qualify($name);
    }

    /**
     * Returns the names that a function call as written may mean, in the
     * order PHP tries them: the namespaced name, then the global one.
     *
     * @return list<string>
     */
    public function functionCandidates(string $name): array
    {
        if ($name !== '' && $name[0] === '\\') {
            return [substr($name, 1)];
        }
        if (strpos($name, '\\') !== false) {
            return [$this->resolveClass($name)];
        }
        $lower = strtolower($name);
        if (isset($this->functions[$lower])) {
            return [$this->functions[$lower]];
        }
        return $this->ns === '' ? [$name] : [$this->ns . '\\' . $name, $name];
    }

    /**
     * Prefixes a name with this block's namespace.
     */
    private function qualify(string $name): string
    {
        return $this->ns === '' ? $name : $this->ns . '\\' . $name;
    }
}
