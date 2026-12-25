<?php

/**
 * The web action that lends a book.
 */

declare(strict_types=1);

namespace Lending\Http\Controllers;

use Illuminate\Http\Request;
use Lending\Domain\BookId;
use Lending\Domain\Loan;
use Lending\Library;

/**
 * Lends one book to the member who asks.
 */
final class LoanController
{
    /**
     * Takes the library from the container.
     */
    public function __construct(private Library $library)
    {
    }

    /**
     * Lends the book to the member of the request.
     */
    public function __invoke(Request $request, string $id): Loan
    {
        $member = $this->library->member($request->input('email'));
        return $this->library->borrow(BookId::fromString($id), $member);
    }
}
