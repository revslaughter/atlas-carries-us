<?php

// The assertions of the PHP adapter's tests: each throws with a message
// that reads as a sentence when a check fails.

declare(strict_types=1);

/**
 * Checks values and throws when a check fails.
 */
final class Assert
{
    /**
     * Fails unless two values are the same.
     */
    public static function same(mixed $want, mixed $got, string $what): void
    {
        if ($want !== $got) {
            throw new RuntimeException(sprintf("%s\n  want: %s\n  got:  %s", $what, var_export($want, true), var_export($got, true)));
        }
    }

    /**
     * Fails unless a condition holds.
     */
    public static function true(bool $cond, string $what): void
    {
        if (!$cond) {
            throw new RuntimeException($what);
        }
    }
}
