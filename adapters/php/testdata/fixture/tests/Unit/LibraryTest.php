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
    /** The library under test, new for each test. */
    private Library $library;

    /**
     * Opens an empty library.
     */
    protected function setUp(): void
    {
        $this->library = Library::demo([]);
    }

    /**
     * A new library knows no member.
     */
    public function test_knows_no_member(): void
    {
        $this->assertNull($this->library->member('nobody'));
    }

    /**
     * An empty store counts no books; a helper makes the store.
     */
    public function test_empty_store(): void
    {
        $this->assertSame(0, $this->store()->count());
    }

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
    private function store(): MemoryStore
    {
        return new MemoryStore();
    }
}
