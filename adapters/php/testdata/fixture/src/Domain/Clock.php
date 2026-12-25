<?php

/**
 * The library's view of time.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * Tells the time, so tests can stop it.
 */
interface Clock
{
    /**
     * Returns the time now.
     */
    public function now(): \DateTimeImmutable;
}
