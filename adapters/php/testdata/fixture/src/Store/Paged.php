<?php

/**
 * A trait for stores that hand out pages.
 */

declare(strict_types=1);

namespace Lending\Store;

/**
 * Cuts the books of a store into pages.
 */
trait Paged
{
    use CountsWrites;

    /**
     * Returns one page of books.
     *
     * @return Page<\Lending\Domain\Book>
     */
    public function page(int $number, int $size = 10): Page
    {
        return new Page(array_slice($this->all(), ($number - 1) * $size, $size));
    }
}
