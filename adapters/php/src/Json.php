<?php

// Writes the document as JSON with two-space indents, the form of the
// other adapters' golden files.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Encodes a document as stable, readable JSON.
 */
final class Json
{
    /**
     * Encodes a value with two-space indents and a final newline.
     */
    public static function encode(mixed $value): string
    {
        $text = json_encode($value, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR | JSON_INVALID_UTF8_SUBSTITUTE);
        // json_encode indents with four spaces; strings hold no raw line
        // breaks, so each line's leading spaces belong to the indent.
        $text = preg_replace_callback('/^( +)/m', fn ($m) => str_repeat(' ', intdiv(strlen($m[1]), 2)), $text) ?? $text;
        return $text . "\n";
    }
}
