<?php

// One symbol that the index found: a class-like, a function, a member or a
// constant, with what later passes need to resolve uses of it.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node;

/**
 * Holds one declaration and the facts that the output and the resolver read.
 */
final class Sym
{
    /** The symbol's ID (docs/schema.md section 3). */
    public string $id = '';

    /** The neutral kind of the schema. */
    public string $kind;

    /** The PHP word for it. */
    public string $languageKind;

    /** The declared name; a property keeps no `$` here. */
    public string $name;

    /** The ID of the owning symbol or file. */
    public string $parent = '';

    /** The class-like that owns a member, or null for a top-level symbol. */
    public ?Sym $owner = null;

    /** The file that declares it. */
    public SourceFile $file;

    /** The scope of names where it sits. */
    public NameCtx $ctx;

    /** The first line of the declaration. */
    public int $line = 1;

    /** The last line of the declaration. */
    public int $endLine = 1;

    /** True when code outside the unit may use it. */
    public bool $exported = true;

    /** @var list<string> Words such as `public` and `static`. */
    public array $modifiers = [];

    /** @var list<string> Attributes, as written. */
    public array $annotations = [];

    /** The declaration's syntax node; null for a member that a PHPDoc tag makes. */
    public ?Node $node = null;

    /** The parsed doc comment, if any. */
    public ?DocBlock $doc = null;

    /** The fully qualified name of a class-like, function or constant. */
    public string $fqn = '';

    /** The fully qualified name of a class's parent class. */
    public ?string $extends = null;

    /** @var list<string> Interfaces that a class implements, or that an interface extends. */
    public array $interfaces = [];

    /** @var list<string> Traits that a class-like uses. */
    public array $traits = [];

    /** @var list<array{trait: string, method: string, not: list<string>}> The rules `T::m insteadof U`: the trait that gives a method, the method in lower case, and the traits that do not. */
    public array $precedence = [];

    /** @var array<string, array{trait: ?string, method: string}> The rules `T::m as n`: the method of a trait behind each new name, keyed by lower-case new name. */
    public array $aliases = [];

    /** @var array<string, Sym> A class-like's methods, keyed by lower-case name. */
    public array $methods = [];

    /** @var array<string, Sym> A class-like's properties, keyed by name. */
    public array $props = [];

    /** @var array<string, Sym> A class-like's constants and enum cases, keyed by name. */
    public array $consts = [];

    /** For a facade of the project: the class that its accessor names. */
    public ?string $facadeTarget = null;

    /** @var array<string, true> Lower-case template names that `@template` declares. */
    public array $templates = [];

    /** @var list<Param> A callable's parameters. */
    public array $params = [];

    /** A callable's declared return type. */
    public ?Type $returnType = null;

    /** A callable's `@return` type. */
    public ?Type $docReturn = null;

    /** The signature as written, up to the body. */
    public ?string $signature = null;

    /** The declared type of a property, or the `@var` type. */
    public ?Type $type = null;

    /** A second type of a property from `@var`, beside its declared type. */
    public ?Type $docType = null;

    /** The value of a constant, as written. */
    public ?string $value = null;

    /** True for a member that a `@method` or `@property` tag makes. */
    public bool $magic = false;

    /** True for a static method or property. */
    public bool $static = false;

    /** For a property without a type: the classes that assignments in the class's methods give it. */
    public array $assigned = [];

    /**
     * Starts a symbol of one kind.
     */
    public function __construct(string $kind, string $languageKind, string $name, SourceFile $file, NameCtx $ctx)
    {
        $this->kind = $kind;
        $this->languageKind = $languageKind;
        $this->name = $name;
        $this->file = $file;
        $this->ctx = $ctx;
    }

    /**
     * Reports whether the symbol is a class, interface, trait or enum.
     */
    public function isClassLike(): bool
    {
        return in_array($this->kind, ['class', 'interface', 'trait', 'enum'], true);
    }

    /**
     * Reports whether the symbol is a function, method or constructor.
     */
    public function isCallable(): bool
    {
        return in_array($this->kind, ['function', 'method', 'constructor'], true);
    }

    /**
     * Returns the class that a value of the property holds, from its
     * declared type, its `@var` tag, or its assignments.
     */
    public function valueType(): ?Type
    {
        foreach ([$this->docType, $this->type] as $t) {
            if ($t !== null && ($t->single !== null || $t->elem !== null)) {
                return $t;
            }
        }
        return $this->type ?? $this->docType;
    }

    /**
     * Returns the return type that types a call's value: the `@return` tag
     * when it says more, else the declared type.
     */
    public function resultType(): ?Type
    {
        foreach ([$this->docReturn, $this->returnType] as $t) {
            if ($t !== null && ($t->single !== null || $t->elem !== null)) {
                return $t;
            }
        }
        return $this->returnType ?? $this->docReturn;
    }

    /**
     * Returns the ID of the unit that holds the symbol.
     */
    public function unit(): string
    {
        return $this->file->unit;
    }
}
