<?php

/**
 * The ID of a book.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * Names one book, such as `b-12`.
 */
readonly class BookId implements \Stringable
{
    /**
     * Wraps an ID's text.
     */
    public function __construct(public string $value)
    {
    }

    /**
     * Reads an ID from its text.
     */
    public static function fromString(string $value): self
    {
        return new self(trim($value));
    }

    /**
     * Returns the ID's text.
     */
    public function __toString(): string
    {
        return $this->value;
    }
}
