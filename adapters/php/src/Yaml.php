<?php

// A small reader for the part of YAML that route files use: nested maps
// by indentation, block lists, flow lists such as [GET, POST], and plain or
// quoted scalars. It needs no extension and reads no other YAML: it skips
// the deeper lines of a value that it does not read, such as a text after >.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Reads a YAML text into nested arrays, with the line of each key.
 */
final class Yaml
{
    /** @var list<array{indent: int, line: int, text: string}> The lines that hold content. */
    private array $lines = [];

    /** The index of the next line. */
    private int $pos = 0;

    /**
     * Reads a YAML text. Each map value comes back as a pair: `value` and
     * `line`, the line of its key.
     *
     * @return array<string, array{value: mixed, line: int}>
     */
    public static function parse(string $text): array
    {
        $y = new self();
        // Not \R: without the flag u, it also splits at the byte 0x85, which
        // UTF-8 uses inside characters such as Å.
        foreach (preg_split('/\r\n?|\n/', $text) ?: [] as $i => $raw) {
            $line = self::uncomment($raw);
            if (trim($line) === '' || trim($line) === '---') {
                continue;
            }
            $y->lines[] = ['indent' => strlen($line) - strlen(ltrim($line, ' ')), 'line' => $i + 1, 'text' => trim($line)];
        }
        if ($y->lines === []) {
            return [];
        }
        $value = $y->block($y->lines[0]['indent']);
        return is_array($value) && !array_is_list($value) ? $value : [];
    }

    /**
     * Removes a comment that starts with `#` outside quotes.
     */
    private static function uncomment(string $line): string
    {
        $quote = null;
        for ($i = 0; $i < strlen($line); $i++) {
            $c = $line[$i];
            if ($quote !== null) {
                if ($c === $quote) {
                    $quote = null;
                }
            } elseif ($c === '"' || $c === '\'') {
                $quote = $c;
            } elseif ($c === '#' && ($i === 0 || ctype_space($line[$i - 1]))) {
                return rtrim(substr($line, 0, $i));
            }
        }
        return rtrim($line);
    }

    /**
     * Reads the block of lines at one indent: a map or a list. It skips
     * each deeper line that no value of the block reads.
     *
     * @return array<mixed>
     */
    private function block(int $indent): array
    {
        $first = $this->lines[$this->pos] ?? null;
        if ($first === null) {
            return [];
        }
        if (str_starts_with($first['text'], '- ') || $first['text'] === '-') {
            $out = [];
            while (($l = $this->lines[$this->pos] ?? null) !== null && $l['indent'] >= $indent) {
                if ($l['indent'] === $indent && $l['text'] !== '-' && !str_starts_with($l['text'], '- ')) {
                    break;
                }
                $this->pos++;
                if ($l['indent'] === $indent) {
                    $out[] = self::scalar(trim(substr($l['text'], 1)));
                }
            }
            return $out;
        }
        $out = [];
        while (($l = $this->lines[$this->pos] ?? null) !== null && $l['indent'] >= $indent) {
            if ($l['indent'] > $indent || preg_match('/^("[^"]*"|\'[^\']*\'|[^:]+?)\s*:(?:\s+(.*))?$/', $l['text'], $m) !== 1) {
                $this->pos++;
                continue;
            }
            $this->pos++;
            $key = (string) self::scalar($m[1]);
            $rest = $m[2] ?? '';
            if ($rest !== '') {
                $value = self::scalar($rest[0] === '[' ? $this->flow($rest, $indent) : $rest);
            } else {
                $next = $this->lines[$this->pos] ?? null;
                if ($next !== null && ($next['indent'] > $indent || ($next['indent'] === $indent && str_starts_with($next['text'], '- ')))) {
                    $value = $this->block($next['indent']);
                } else {
                    $value = null;
                }
            }
            $out[$key] = ['value' => $value, 'line' => $l['line']];
        }
        return $out;
    }

    /**
     * Joins a flow list that goes on over the next lines, up to its `]`.
     * The lines must sit deeper than the key's indent, or hold the `]` alone.
     */
    private function flow(string $text, int $indent): string
    {
        $end = $this->pos;
        while (!str_ends_with($text, ']')) {
            $l = $this->lines[$end++] ?? null;
            if ($l === null || ($l['indent'] <= $indent && $l['text'] !== ']')) {
                return $text;
            }
            $text .= ' ' . $l['text'];
        }
        $this->pos = $end;
        return rtrim(substr($text, 0, -1), ', ') . ']';
    }

    /**
     * Reads one scalar or flow list.
     */
    private static function scalar(string $text): mixed
    {
        $text = trim($text);
        if ($text === '' || $text === '~' || strtolower($text) === 'null') {
            return null;
        }
        if ($text[0] === '[' && str_ends_with($text, ']')) {
            $inner = trim(substr($text, 1, -1));
            if ($inner === '') {
                return [];
            }
            return array_map(fn ($p) => self::scalar($p), str_getcsv($inner, ',', '"', '\\'));
        }
        if (strlen($text) >= 2 && ($text[0] === '"' || $text[0] === '\'') && $text[strlen($text) - 1] === $text[0]) {
            $inner = substr($text, 1, -1);
            return $text[0] === '"' ? stripcslashes($inner) : str_replace("''", "'", $inner);
        }
        return $text;
    }

    /**
     * Strips the line numbers from parsed YAML, leaving plain values.
     */
    public static function plain(mixed $value): mixed
    {
        if (!is_array($value)) {
            return $value;
        }
        if (array_is_list($value)) {
            return array_map([self::class, 'plain'], $value);
        }
        $out = [];
        foreach ($value as $k => $v) {
            $out[$k] = self::plain(is_array($v) && array_key_exists('value', $v) && array_key_exists('line', $v) ? $v['value'] : $v);
        }
        return $out;
    }
}
