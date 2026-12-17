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
        public readonly Book $book,
        public readonly Member $member,
        private \DateTimeImmutable $due,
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
