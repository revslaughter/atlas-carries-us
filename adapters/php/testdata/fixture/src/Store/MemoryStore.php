<?php

/**
 * A store in memory.
 */

declare(strict_types=1);

namespace Lending\Store;

use Lending\Domain\Book;
use Lending\Domain\BookId;

/**
 * Keeps books in an array, for tests and demos.
 */
final class MemoryStore extends AbstractStore
{
    /** @var array<string, Book> The books, keyed by ID. */
    private array $books = [];

    /**
     * Fills the store with books.
     */
    public function __construct(Book ...$books)
    {
        parent::__construct('memory');
        foreach ($books as $book) {
            $this->save($book);
        }
    }

    /**
     * Finds a book by its ID.
     */
    public function find(BookId $id): ?Book
    {
        return $this->books[(string) $id] ?? null;
    }

    /**
     * Saves a book.
     */
    public function save(Book $book): void
    {
        $this->books[$book->id->value] = $book;
        $this->remember();
    }

    /**
     * Returns every book.
     *
     * @return list<Book>
     */
    public function all(): array
    {
        return array_values($this->books);
    }
}
