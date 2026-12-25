<?php

// Splits a PHPDoc comment into its text and its block tags, without
// turning either into the data format; DocFormat does that.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Holds one PHPDoc comment: the text as written, the description lines and
 * the tags.
 */
final class DocBlock
{
    /** The comment without its markers. */
    public string $raw;

    /** @var list<string> The lines before the first tag. */
    public array $lines = [];

    /** @var list<array{name: string, body: string}> Each tag, its name without `@` and its text with lines joined by "\n". */
    public array $tags = [];

    /**
     * Parses a comment as written, with its `/**` and `*\/` markers.
     */
    public function __construct(string $comment)
    {
        $this->raw = self::strip($comment);
        $fence = false;
        $current = null;
        foreach (explode("\n", $this->raw) as $line) {
            if (preg_match('/^\s*(```|~~~)/', $line) === 1) {
                $fence = !$fence;
            }
            if (!$fence && preg_match('/^@([A-Za-z][\w:\\\\-]*)(?:\s+(.*))?$/s', $line, $m) === 1) {
                if ($current !== null) {
                    $this->tags[] = $current;
                }
                $current = ['name' => $m[1], 'body' => $m[2] ?? ''];
                continue;
            }
            if ($current !== null) {
                $current['body'] .= "\n" . $line;
            } else {
                $this->lines[] = $line;
            }
        }
        if ($current !== null) {
            $this->tags[] = $current;
        }
        foreach ($this->tags as $i => $tag) {
            $this->tags[$i]['body'] = rtrim($tag['body']);
        }
        while ($this->lines !== [] && trim($this->lines[count($this->lines) - 1]) === '') {
            array_pop($this->lines);
        }
    }

    /**
     * Removes the comment markers and the leading `*` of each line.
     */
    public static function strip(string $comment): string
    {
        $text = preg_replace('~^/\*\*+~', '', $comment) ?? $comment;
        $text = preg_replace('~\*+/$~', '', $text) ?? $text;
        // Not \R: without the flag u, it also splits at the byte 0x85, which
        // UTF-8 uses inside characters such as Å.
        $lines = preg_split('/\r\n?|\n/', $text) ?: [];
        $out = [];
        foreach ($lines as $line) {
            $line = rtrim($line);
            if (preg_match('/^\s*\*(?!\/)( ?)(.*)$/s', $line, $m) === 1) {
                $line = $m[2];
            } else {
                $line = ltrim($line);
            }
            $out[] = $line;
        }
        while ($out !== [] && trim($out[0]) === '') {
            array_shift($out);
        }
        while ($out !== [] && trim($out[count($out) - 1]) === '') {
            array_pop($out);
        }
        return implode("\n", $out);
    }

    /**
     * Returns every tag of one name, such as `param`.
     *
     * @return list<string> The bodies of the tags.
     */
    public function all(string $name): array
    {
        $out = [];
        foreach ($this->tags as $tag) {
            if (strcasecmp($tag['name'], $name) === 0) {
                $out[] = $tag['body'];
            }
        }
        return $out;
    }

    /**
     * Reports whether the comment holds a tag of one name.
     */
    public function has(string $name): bool
    {
        foreach ($this->tags as $tag) {
            if (strcasecmp($tag['name'], $name) === 0) {
                return true;
            }
        }
        return false;
    }

    /**
     * Splits a tag body that starts with a type: the type, then the rest.
     * A type may hold spaces inside `<…>`, `{…}` and `(…)`.
     *
     * @return array{0: string, 1: string}
     */
    public static function splitType(string $body): array
    {
        $body = ltrim($body);
        $depth = 0;
        $len = strlen($body);
        for ($i = 0; $i < $len; $i++) {
            $c = $body[$i];
            if ($c === '<' || $c === '{' || $c === '(' || $c === '[') {
                $depth++;
            } elseif (($c === '>' || $c === '}' || $c === ')' || $c === ']') && $depth > 0) {
                $depth--;
            } elseif ($depth === 0 && ctype_space($c)) {
                $prev = $i > 0 ? $body[$i - 1] : '';
                $next = ltrim(substr($body, $i));
                // A union or intersection may hold spaces around | and &.
                if ($prev === '|' || $prev === '&' || ($next !== '' && ($next[0] === '|' || $next[0] === '&'))) {
                    continue;
                }
                return [substr($body, 0, $i), ltrim(substr($body, $i))];
            }
        }
        return [$body, ''];
    }

    /**
     * Parses a `@param`, `@var` or `@property` body into its type, its
     * variable name with `$`, and its text. Either the type or the name may
     * be missing.
     *
     * @return array{type: string, name: string, text: string}
     */
    public static function typedName(string $body): array
    {
        $body = trim($body);
        if ($body !== '' && ($body[0] === '$' || str_starts_with($body, '...$') || str_starts_with($body, '&$'))) {
            [$name, $text] = self::splitWord($body);
            return ['type' => '', 'name' => ltrim($name, '.&'), 'text' => $text];
        }
        [$type, $rest] = self::splitType($body);
        $rest = ltrim($rest);
        if ($rest !== '' && ($rest[0] === '$' || str_starts_with($rest, '...$') || str_starts_with($rest, '&$') || str_starts_with($rest, '&...$'))) {
            [$name, $text] = self::splitWord($rest);
            return ['type' => $type, 'name' => ltrim($name, '.&'), 'text' => $text];
        }
        return ['type' => $type, 'name' => '', 'text' => $rest];
    }

    /**
     * Splits off the first word of a text.
     *
     * @return array{0: string, 1: string}
     */
    private static function splitWord(string $text): array
    {
        $parts = preg_split('/\s+/', trim($text), 2) ?: [''];
        return [$parts[0], $parts[1] ?? ''];
    }
}
