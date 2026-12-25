<?php

// The error for a request whose adapter option holds a value that the
// adapter cannot use.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Says that a request gives an option a value that does not work, and which values do.
 */
final class BadOption extends \RuntimeException
{
}
