<?php

// Answers questions about the class hierarchy of the project: which
// method a call on a class reaches, which property a fetch reads, and what
// a method overrides. Lookups ignore case, as PHP does for class and method
// names.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node\Name;

/**
 * Looks up members through parents, traits and interfaces.
 */
final class Resolver
{
    /**
     * Wraps the index of a project.
     *
     * @param bool $tests True to find the classes of the test files too, which the map leaves out.
     */
    public function __construct(
        /** The symbols that names resolve against. */
        public Index $index,
        /** True when the resolver also knows the classes of the test files. */
        private bool $tests = false,
    ) {
    }

    /**
     * Returns the class-like of the project with a fully qualified name, or null.
     */
    public function cls(?string $fqn): ?Sym
    {
        if ($fqn === null || $fqn === '' || $fqn === Type::RECEIVER) {
            return null;
        }
        $key = strtolower(ltrim($fqn, '\\'));
        return $this->index->classes[$key] ?? ($this->tests ? $this->index->testClasses[$key] ?? null : null);
    }

    /**
     * Returns the function of the project that a name in a call means, in
     * PHP's order: the one in the namespace of the call, then the global one.
     */
    public function function(Name $name): ?Sym
    {
        $ns = $name->getAttribute('namespacedName');
        $local = $ns instanceof Name ? $this->index->functions[strtolower($ns->toString())] ?? null : null;
        return $local ?? $this->index->functions[strtolower($name->toString())] ?? null;
    }

    /**
     * Returns the class-likes whose members a class holds, in PHP's order:
     * the class, the traits it uses, then its parent and the parent's
     * traits, and so on up.
     *
     * @return list<Sym>
     */
    public function chain(Sym $cls): array
    {
        $out = [];
        $seen = [];
        foreach ($this->line($cls) as $c) {
            $seen[$c->id] = true;
            $out[] = $c;
            foreach ($this->traits($c, $seen) as $t) {
                $out[] = $t;
            }
        }
        return $out;
    }

    /**
     * Returns the traits that a class-like uses, and the traits they use.
     *
     * @param array<string, true> $seen
     * @return list<Sym>
     */
    private function traits(Sym $cls, array &$seen): array
    {
        $out = [];
        foreach ($cls->traits as $name) {
            $t = $this->cls($name);
            if ($t === null || isset($seen[$t->id])) {
                continue;
            }
            $seen[$t->id] = true;
            $out[] = $t;
            foreach ($this->traits($t, $seen) as $inner) {
                $out[] = $inner;
            }
        }
        return $out;
    }

    /**
     * Returns every interface of the project that a class-like implements or
     * extends, nearest first.
     *
     * @return list<Sym>
     */
    public function interfaces(Sym $cls): array
    {
        $out = [];
        $seen = [];
        $queue = [];
        foreach ($this->chain($cls) as $c) {
            foreach ($c->interfaces as $name) {
                $queue[] = $name;
            }
        }
        while ($queue !== []) {
            $i = $this->cls(array_shift($queue));
            if ($i === null || isset($seen[$i->id]) || $i === $cls) {
                continue;
            }
            $seen[$i->id] = true;
            $out[] = $i;
            foreach ($i->interfaces as $name) {
                $queue[] = $name;
            }
        }
        return $out;
    }

    /**
     * Finds the method that one class-like holds under a lower-case name,
     * its parents left out: its own, else one of its traits, by the rules
     * `as` and `insteadof` of its `use` statements.
     *
     * @param bool $own False to look at the traits only.
     * @param Sym|null $magic Receives the first `@method` tag of that name, unless it holds one.
     * @param array<string, true> $seen The class-likes looked at so far, to stop cycles.
     * @return Sym|false|null The method, null when there is none, or false when a rule names a trait off the map.
     */
    private function held(Sym $c, string $key, bool $own, ?Sym &$magic, array $seen = []): Sym|false|null
    {
        if (isset($seen[$c->id])) {
            return null;
        }
        $seen[$c->id] = true;
        $m = $own ? $c->methods[$key] ?? null : null;
        if ($m !== null && !$m->magic) {
            return $m;
        }
        $magic ??= $m;
        $alias = $c->aliases[$key] ?? null;
        if ($alias !== null) {
            foreach ($alias['trait'] !== null ? [$alias['trait']] : $c->traits as $name) {
                $t = $this->cls($name);
                $m = $t !== null ? $this->held($t, $alias['method'], true, $magic, $seen) : null;
                if ($m !== null) {
                    return $m;
                }
            }
            return false;
        }
        $not = [];
        foreach ($c->precedence as $rule) {
            if ($rule['method'] === $key) {
                if ($this->cls($rule['trait']) === null) {
                    return false;
                }
                foreach ($rule['not'] as $name) {
                    $not[strtolower($name)] = true;
                }
            }
        }
        foreach ($c->traits as $name) {
            $t = isset($not[strtolower($name)]) ? null : $this->cls($name);
            $m = $t !== null ? $this->held($t, $key, true, $magic, $seen) : null;
            if ($m !== null) {
                return $m;
            }
        }
        return null;
    }

    /**
     * Returns a class-like and the parents of it on the map, nearest first.
     *
     * @return list<Sym>
     */
    private function line(Sym $cls): array
    {
        $out = [];
        $cur = $cls;
        while ($cur !== null && !isset($out[$cur->id])) {
            $out[$cur->id] = $cur;
            $cur = $this->cls($cur->extends);
        }
        return array_values($out);
    }

    /**
     * Finds the method that a call `name()` on a class reaches: code first,
     * through the class, its traits and parents, then the interfaces, then
     * the `@method` tags.
     */
    public function method(?string $fqn, string $name): ?Sym
    {
        $cls = $this->cls($fqn);
        if ($cls === null) {
            return null;
        }
        $key = strtolower($name);
        $magic = null;
        foreach ($this->line($cls) as $c) {
            $m = $this->held($c, $key, true, $magic);
            if ($m !== null) {
                return $m !== false ? $m : null;
            }
        }
        foreach ($this->interfaces($cls) as $i) {
            $m = $i->methods[$key] ?? null;
            if ($m !== null && !$m->magic) {
                return $m;
            }
            $magic ??= $m;
        }
        return $magic;
    }

    /**
     * Finds a property of a class through its traits and parents.
     */
    public function property(?string $fqn, string $name): ?Sym
    {
        $cls = $this->cls($fqn);
        if ($cls === null) {
            return null;
        }
        foreach ($this->chain($cls) as $c) {
            if (isset($c->props[$name])) {
                return $c->props[$name];
            }
        }
        return null;
    }

    /**
     * Finds a constant or enum case of a class through its parents and interfaces.
     */
    public function constant(?string $fqn, string $name): ?Sym
    {
        $cls = $this->cls($fqn);
        if ($cls === null) {
            return null;
        }
        foreach ([...$this->chain($cls), ...$this->interfaces($cls)] as $c) {
            if (isset($c->consts[$name])) {
                return $c->consts[$name];
            }
        }
        return null;
    }

    /**
     * Returns the type of a property's value as a pair of the class and the
     * class of its elements, from its types or its assignments.
     *
     * @return array{0: ?string, 1: ?string}|null
     */
    public function propertyType(Sym $prop): ?array
    {
        $t = $prop->valueType();
        if ($t !== null) {
            return $t->single !== null || $t->elem !== null ? [$t->single === Type::RECEIVER ? $prop->owner?->fqn : $t->single, $t->elem] : null;
        }
        if ($prop->assigned === []) {
            return null;
        }
        $first = $prop->assigned[0];
        foreach ($prop->assigned as $a) {
            if ($a === null || strcasecmp($a, (string) $first) !== 0) {
                return null;
            }
        }
        return [$first, null];
    }

    /**
     * Finds the method that a method overrides: the same name in the nearest
     * ancestor, through the class's own traits and its parents first, then
     * its interfaces. PHP overrides no private method of a parent, so those
     * do not count.
     */
    public function overridden(Sym $method): ?Sym
    {
        $cls = $method->owner;
        if ($cls === null || $method->magic || $method->kind === 'constructor' || $cls->kind === 'trait') {
            return null;
        }
        $key = strtolower($method->name);
        $magic = null;
        foreach ($this->line($cls) as $c) {
            $m = $this->held($c, $key, $c !== $cls, $magic);
            if ($m instanceof Sym && $m !== $method && ($c === $cls || !in_array('private', $m->modifiers, true))) {
                return $m;
            }
        }
        foreach ($this->interfaces($cls) as $i) {
            $m = $i->methods[$key] ?? null;
            if ($m !== null && !$m->magic && $m !== $method) {
                return $m;
            }
        }
        return null;
    }

    /**
     * Returns the constructor that `new X` runs, found through the parents.
     */
    public function constructor(?string $fqn): ?Sym
    {
        $cls = $this->cls($fqn);
        if ($cls === null) {
            return null;
        }
        $magic = null;
        foreach ($this->line($cls) as $c) {
            $m = $this->held($c, '__construct', true, $magic);
            if ($m !== null) {
                return $m !== false ? $m : null;
            }
        }
        return null;
    }

    /**
     * Reports whether a class-like of the project extends a class, uses a
     * trait or implements an interface outside it, so that a member that
     * it lacks may sit there.
     */
    public function leavesProject(Sym $cls): bool
    {
        foreach ([...$this->chain($cls), ...$this->interfaces($cls)] as $c) {
            foreach ([$c->extends, ...$c->traits, ...$c->interfaces] as $name) {
                if ($name !== null && $this->cls($name) === null) {
                    return true;
                }
            }
        }
        return false;
    }
}
