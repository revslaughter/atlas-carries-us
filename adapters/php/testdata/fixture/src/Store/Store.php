<?php

/**
 * The storage contract.
 */

declare(strict_types=1);

namespace Lending\Store;

use Lending\Domain\Book;
use Lending\Domain\BookId;

/**
 * Keeps the books of a library.
 */
interface Store extends \Countable
{
    /**
     * Finds a book by its ID.
     */
    public function find(BookId $id): ?Book;

    /**
     * Saves a book, new or changed.
     */
    public function save(Book $book): void;

    /**
     * Returns every book.
     *
     * @return list<Book>
     */
    public function all(): array;
}
