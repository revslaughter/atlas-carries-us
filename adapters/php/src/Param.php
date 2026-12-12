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
        public string $name,
        public ?Type $type,
        public ?Type $docType,
        public ?string $default,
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
