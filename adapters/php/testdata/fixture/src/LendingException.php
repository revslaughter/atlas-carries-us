<?php

/**
 * The library's one exception.
 */

declare(strict_types=1);

namespace Lending;

/**
 * Says that a lending rule refused a request.
 */
class LendingException extends \RuntimeException
{
}
