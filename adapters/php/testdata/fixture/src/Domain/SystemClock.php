<?php

/**
 * The clock of the machine.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * Tells the time of the machine.
 */
final class SystemClock implements Clock
{
    /**
     * Returns the time now.
     */
    public function now(): \DateTimeImmutable
    {
        return new \DateTimeImmutable();
    }
}
