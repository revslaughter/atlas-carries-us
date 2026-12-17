<?php

/**
 * Where a book stands in the lending cycle.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * The status of a book.
 */
enum Status: string implements Labelled
{
    /** On the shelf, free to borrow. */
    case OnShelf = 'on-shelf';

    /** With a member. */
    case Lent = 'lent';

    /** The status of a new book. */
    public const DEFAULT = self::OnShelf;

    /**
     * Reports whether a book of this status may go out.
     */
    public function lendable(): bool
    {
        return $this === self::OnShelf;
    }

    /**
     * Returns the status for people.
     */
    public function label(): string
    {
        return match ($this) {
            self::OnShelf => 'On the shelf',
            self::Lent => 'Lent',
        };
    }
}
