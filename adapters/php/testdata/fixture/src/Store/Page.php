<?php

/**
 * One page of a list.
 */

declare(strict_types=1);

namespace Lending\Store;

/**
 * Holds the items of one page.
 *
 * @template T
 */
final class Page
{
    /**
     * Holds the items.
     *
     * @param list<T> $items The items of the page.
     */
    public function __construct(public readonly array $items)
    {
    }

    /**
     * Returns the first item, or null on an empty page.
     *
     * @return T|null
     */
    public function first(): mixed
    {
        return $this->items[0] ?? null;
    }
}
