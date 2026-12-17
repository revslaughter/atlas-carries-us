<?php

/**
 * A book of the library.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * One copy of a book, with its place in the lending cycle.
 */
final class Book
{
    /**
     * Makes a book.
     *
     * @param BookId $id The book's ID.
     * @param string $title The title as printed.
     */
    public function __construct(
        public readonly BookId $id,
        public readonly string $title,
        public readonly Status $status = Status::DEFAULT,
    ) {
    }

    /**
     * Returns a copy of the book with another status.
     */
    public function withStatus(Status $status): static
    {
        return new static($this->id, $this->title, $status);
    }

    /**
     * Reports whether a member may borrow the book now.
     */
    public function isAvailable(): bool
    {
        return $this->status->lendable();
    }
}
