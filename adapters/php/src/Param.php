<?php

// One parameter of a function or method, as the signature shows it.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Holds a parameter's name, types and default.
 */
final class Param
{
    /**
     * Holds the facts about one parameter.
     *
     * @param string $name The name with its `$`.
     * @param Type|null $type The declared type.
     * @param Type|null $docType The `@param` type.
     * @param string|null $default The default value, as written.
     * @param bool $rest True for a variadic parameter (`...$xs`).
     */
    public function __construct(
        /** The name with its `$`. */
        public string $name,
        /** The declared type, or null. */
        public ?Type $type,
        /** The `@param` type, or null. */
        public ?Type $docType,
        /** The default value as written, or null. */
        public ?string $default,
        /** True for a variadic parameter (`...$xs`). */
        public bool $rest,
    ) {
    }

    /**
     * Returns the type that types the parameter's value: the `@param` tag
     * when it says more, else the declared type.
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
     * Returns the type text that a reader sees: the declared type, else the `@param` type.
     */
    public function text(): string
    {
        return $this->type?->text ?? $this->docType?->text ?? '';
    }
}
