<?php

/**
 * A trait that counts writes.
 */

declare(strict_types=1);

namespace Lending\Store;

/**
 * Counts the writes of a store.
 */
trait CountsWrites
{
    /** How many writes the store made. */
    private int $writes = 0;

    /**
     * Counts one write.
     */
    protected function remember(): void
    {
        $this->writes++;
    }

    /**
     * Returns how many writes the store made.
     */
    public function writes(): int
    {
        return $this->writes;
    }
}
