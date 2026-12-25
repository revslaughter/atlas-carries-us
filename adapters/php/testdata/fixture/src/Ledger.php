<?php

/**
 * The ledger: every loan in the order the library made them.
 */

declare(strict_types=1);

namespace Lending;

use Lending\Domain\Loan;

/**
 * Records loans.
 */
final class Ledger
{
    /**
     * Opens a ledger, empty unless it takes over older loans.
     */
    public function __construct(
        /** @var list<Loan> The loans, oldest first. */
        private array $loans = [],
    ) {
    }

    /**
     * Records one loan.
     */
    public function record(Loan $loan): void
    {
        $this->loans[] = $loan;
    }

    /**
     * Returns every loan.
     *
     * @return list<Loan>
     */
    public function all(): array
    {
        return $this->loans;
    }
}
