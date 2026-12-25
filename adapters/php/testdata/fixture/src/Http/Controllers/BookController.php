<?php

/**
 * The web pages and API of the books.
 */

declare(strict_types=1);

namespace Lending\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Routing\Controller;
use Lending\Domain\Book;
use Lending\Domain\BookId;
use Lending\Library;
use Lending\Store\Books;
use Lending\Store\Store;

/**
 * Lists, shows, adds, changes and removes books.
 */
class BookController extends Controller
{
    /**
     * Takes the library and the store from the container.
     */
    public function __construct(private Library $library, private Store $store)
    {
    }

    /**
     * Lists the titles on the shelf.
     *
     * @return list<string>
     */
    public function index(): array
    {
        return $this->library->shelf();
    }

    /**
     * Shows one book.
     */
    public function show(string $id): ?Book
    {
        return Books::find(BookId::fromString($id));
    }

    /**
     * Adds a book from a form.
     */
    public function store(Request $request): Book
    {
        $book = new Book(BookId::fromString($request->input('id')), $request->input('title'));
        $this->store->save($book);
        return $book;
    }

    /**
     * Changes a book's title.
     */
    public function update(Request $request, string $id): void
    {
        $old = $this->store->find(BookId::fromString($id));
        $this->store->save(new Book($old->id, $request->input('title'), $old->status));
    }

    /**
     * Removes a book; the store keeps no deletes, so it does nothing yet.
     */
    public function destroy(string $id): void
    {
        $payload = json_decode($id);
        $payload->forget();
    }

    /**
     * Searches the shelf for a word.
     *
     * @return list<string>
     */
    public function search(Request $request): array
    {
        $word = $request->query('q');
        return array_values(array_filter($this->library->shelf(), fn ($t) => str_contains($t, $word)));
    }
}
