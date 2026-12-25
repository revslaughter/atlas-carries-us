<?php

// Matches slash-separated paths against the glob patterns of a request, by
// the rules that every adapter shares.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Matches paths against glob patterns: `**` matches any number of folders,
 * `*` any run of characters inside one name, and `?` one character.
 */
final class Glob
{
    /** @var array<string, string> The regular expression of each pattern seen so far. */
    private static array $cache = [];

    /**
     * Turns one glob pattern into a regular expression for a whole path.
     */
    public static function regex(string $pattern): string
    {
        if (isset(self::$cache[$pattern])) {
            return self::$cache[$pattern];
        }
        $out = '';
        $i = 0;
        $n = strlen($pattern);
        while ($i < $n) {
            if (substr($pattern, $i, 3) === '**/') {
                $out .= '(?:.*/)?';
                $i += 3;
            } elseif (substr($pattern, $i, 3) === '/**' && $i + 3 === $n) {
                $out .= '(?:/.*)?';
                $i += 3;
            } elseif (substr($pattern, $i, 2) === '**') {
                $out .= '.*';
                $i += 2;
            } elseif ($pattern[$i] === '*') {
                $out .= '[^/]*';
                $i++;
            } elseif ($pattern[$i] === '?') {
                $out .= '[^/]';
                $i++;
            } else {
                $out .= preg_quote($pattern[$i], '~');
                $i++;
            }
        }
        return self::$cache[$pattern] = '~^' . $out . '$~s';
    }

    /**
     * Reports whether a path matches any of the patterns.
     *
     * @param list<string> $patterns
     */
    public static function any(string $path, array $patterns): bool
    {
        foreach ($patterns as $p) {
            if (preg_match(self::regex($p), $path) === 1) {
                return true;
            }
        }
        return false;
    }
}
