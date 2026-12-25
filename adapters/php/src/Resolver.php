<?php

// Answers questions about the class hierarchy of the project: which
// method a call on a class reaches, which property a fetch reads, and what
// a method overrides. Lookups ignore case, as PHP does for class and method
// names.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Looks up members through parents, traits and interfaces.
 */
final class Resolver
{
    /**
     * Wraps the index of a project.
     */
    public function __construct(public Index $index)
    {
    }

    /**
     * Returns the class-like of the project with a fully qualified name, or null.
     */
    public function cls(?string $fqn): ?Sym
    {
        if ($fqn === null || $fqn === '' || $fqn === Type::RECEIVER) {
            return null;
        }
        return $this->index->classes[strtolower(ltrim($fqn, '\\'))] ?? null;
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
        $cur = $cls;
        while ($cur !== null && !isset($seen[$cur->id])) {
            $seen[$cur->id] = true;
            $out[] = $cur;
            foreach ($this->traits($cur, $seen) as $t) {
                $out[] = $t;
            }
            $cur = $this->cls($cur->extends);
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
        $chain = $this->chain($cls);
        $magic = null;
        foreach ($chain as $c) {
            $m = $c->methods[$key] ?? null;
            if ($m !== null && !$m->magic) {
                return $m;
            }
            $magic ??= $m;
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
        $inherited = false;
        foreach ($this->chain($cls) as $c) {
            if ($c === $cls) {
                continue;
            }
            // The chain lists the class's own traits before its first parent.
            $inherited = $inherited || $c->kind !== 'trait';
            $m = $c->methods[$key] ?? null;
            if ($m === null || $m->magic || $m === $method || ($inherited && in_array('private', $m->modifiers, true))) {
                continue;
            }
            return $m;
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
        foreach ($this->chain($cls) as $c) {
            $m = $c->methods['__construct'] ?? null;
            if ($m !== null && !$m->magic) {
                return $m;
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
