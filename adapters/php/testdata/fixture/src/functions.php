<?php

/**
 * Functions and constants of the lending namespace.
 */

declare(strict_types=1);

namespace Lending;

use Lending\Domain\Book;

/** How many books one member may hold at once. */
const MAX_LOANS = 3;

/**
 * Formats a book's title for a list.
 */
function format_title(Book $book): string
{
    return strtoupper($book->title) . ' (' . $book->id . ')';
}

if (!function_exists('Lending\today')) {
    /**
     * Returns today's date, unless the host defined its own.
     */
    function today(): string
    {
        return date('Y-m-d');
    }
}
