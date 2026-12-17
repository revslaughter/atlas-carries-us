<?php

/**
 * The library: the rules for lending books.
 */

declare(strict_types=1);

namespace Lending;

use Lending\Domain\Book;
use Lending\Domain\BookId;
use Lending\Domain\Clock;
use Lending\Domain\Loan;
use Lending\Domain\Member;
use Lending\Domain\Status;
use Lending\Domain\SystemClock;
use Lending\Store\MemoryStore;
use Lending\Store\Store;

use function Lending\format_title;

/**
 * Applies the lending rules to the books of a {@see Store}.
 *
 * The rules:
 *
 * - a member borrows a book that sits on the shelf;
 * - a member holds at most `MAX_LOANS` books;
 * - a loan lasts **two weeks**.
 *
 * ```php
 * $library = Library::open();
 * $loan = $library->borrow(BookId::fromString('b-1'), $member);
 * ```
 *
 * @see Ledger
 * @link https://example.org/lending The lending guide
 * @since 1.0.0
 */
#[\Lending\Audited]
class Library
{
    /** The loans so far; the constructor makes it. */
    private $ledger;

    /**
     * Opens a library on a store and a clock.
     *
     * @param Store $store Where the books live.
     * @param Clock|null $clock The clock for due dates; the system clock when null.
     */
    public function __construct(
        private readonly Store $store,
        private ?Clock $clock = null,
    ) {
        $this->ledger = new Ledger();
        $this->clock ??= new SystemClock();
    }

    /**
     * Opens a library on the store that the container holds.
     */
    public static function open(): static
    {
        return new static(app(Store::class));
    }

    /**
     * Lends a book to a member.
     *
     * The book must sit on the shelf. See {@see Library::giveBack()} for the
     * way back.
     *
     * @param BookId $id The book to lend.
     * @param Member $member Who borrows it.
     * @return Loan The new loan.
     * @throws LendingException When the book is out or unknown.
     * @example
     * $loan = $library->borrow($id, $member);
     */
    public function borrow(BookId $id, Member $member): Loan
    {
        $book = $this->store->find($id);
        if ($book === null || !$book->isAvailable()) {
            throw new LendingException('The book ' . $id . ' is not on the shelf.');
        }
        $lent = $book->withStatus(Status::Lent);
        $this->store->save($lent);
        $loan = new Loan($lent, $member, $this->clock->now()->modify('+14 days'));
        $this->ledger->record($loan);
        return $loan;
    }

    /**
     * Takes a book back.
     *
     * @deprecated Use {@see Library::giveBack()}.
     */
    public function returnBook(Loan $loan): void
    {
        $this->giveBack($loan);
    }

    /**
     * Takes a book back and puts it on the shelf.
     */
    public function giveBack(Loan $loan): void
    {
        $this->store->save($loan->book->withStatus(Status::OnShelf));
    }

    /**
     * Lists the titles of the books on the shelf.
     *
     * @return list<string>
     */
    public function shelf(): array
    {
        $titles = [];
        foreach ($this->store->all() as $book) {
            if ($book->isAvailable()) {
                $titles[] = format_title($book);
            }
        }
        usort($titles, fn (string $a, string $b): int => strcmp($a, $b));
        return $titles;
    }

    /**
     * Counts the loans that are past their due date.
     */
    public function overdue(): int
    {
        return count(array_filter($this->ledger->all(), fn (Loan $loan) => $loan->isOverdue($this->clock)));
    }

    /**
     * Finds a member by the address of their mail.
     */
    public function member(string $email): ?Member
    {
        return Member::findByEmail(lending_slug($email));
    }

    /**
     * Fills a store with books for a demo.
     *
     * @param list<string> $titles
     */
    public static function demo(array $titles): self
    {
        $store = new MemoryStore();
        foreach ($titles as $i => $title) {
            $store->save(new Book(BookId::fromString('b-' . $i), $title));
        }
        return new self($store);
    }
}
