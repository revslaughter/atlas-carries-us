<?php

/**
 * A loan of one book to one member.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * Records who holds a book and until when.
 */
class Loan
{
    /**
     * Records a loan.
     */
    public function __construct(
        /** The book that the member holds. */
        public readonly Book $book,
        /** Who holds the book. */
        public readonly Member $member,
        private \DateTimeImmutable $due,
        /** What the librarian noted about the loan. */
        private(set) string $note = '',
    ) {
    }

    /**
     * Reports whether the loan ran past its due date.
     */
    public function isOverdue(Clock $clock): bool
    {
        return $clock->now() > $this->due;
    }
}
