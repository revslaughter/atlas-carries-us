<?php

/**
 * Helpers in the global namespace, which Composer loads on every request.
 */

declare(strict_types=1);

define('LENDING_VERSION', '1.0.0');

/**
 * Turns a text into a lower-case slug.
 */
function lending_slug(string $text): string
{
    return strtolower(trim($text));
}
