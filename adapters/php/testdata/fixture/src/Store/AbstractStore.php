<?php

/**
 * What every store shares.
 */

declare(strict_types=1);

namespace Lending\Store;

use Lending\Domain\Book;
use Lending\Domain\BookId;

/**
 * Counts the books and the writes of a store.
 */
abstract class AbstractStore implements Store
{
    use Paged;

    /**
     * Names the store.
     */
    public function __construct(protected string $name = 'store')
    {
    }

    /**
     * Finds a book by its ID.
     */
    abstract public function find(BookId $id): ?Book;

    /**
     * Counts the books.
     */
    public function count(): int
    {
        return count($this->all());
    }
}
