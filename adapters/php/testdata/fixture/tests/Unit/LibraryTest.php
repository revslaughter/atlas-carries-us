<?php

/**
 * Unit tests of the library, for PHPUnit.
 */

declare(strict_types=1);

namespace Lending\Tests\Unit;

use Lending\Domain\Book;
use Lending\Domain\BookId;
use Lending\Library;
use Lending\Store\MemoryStore;
use PHPUnit\Framework\Attributes\Test;
use PHPUnit\Framework\TestCase;

/**
 * Checks the lending rules.
 */
final class LibraryTest extends TestCase
{
    /**
     * A new library lists its books.
     */
    public function test_shelf_lists_titles(): void
    {
        $library = Library::demo(['Dune']);
        $this->assertSame(['DUNE (b-0)'], $library->shelf());
    }

    /**
     * @test
     */
    public function store_counts_books(): void
    {
        $store = new MemoryStore(new Book(BookId::fromString('b-1'), 'Emma'));
        $this->assertSame(1, $store->count());
    }

    #[Test]
    public function store_finds_a_book(): void
    {
        $store = new MemoryStore();
        $this->assertNull($store->find(BookId::fromString('none')));
    }

    /**
     * A helper, not a test.
     */
    private function helper(): void
    {
    }
}
