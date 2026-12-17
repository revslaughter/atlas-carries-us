<?php

// The error for a request that names a plugin the adapter does not know.

declare(strict_types=1);

namespace Acu\Php\Plugins;

/**
 * Says that a request names an unknown entry-point plugin.
 */
final class UnknownPlugin extends \RuntimeException
{
}
