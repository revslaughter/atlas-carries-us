<?php

// Turns a PHPDoc comment into the data format's doc: the summary, the
// blocks of the description, the tags, and inline text with links
// (docs/schema.md section 8).

declare(strict_types=1);

namespace Acu\Php;

/**
 * Writes one DocBlock in the normal form that the viewer draws.
 */
final class DocFormat
{
    /** @var array<string, true> Lower-case tags that shape symbols, not docs; they stay out of `tags`. */
    private const SHAPING = [
        'var' => true, 'property' => true, 'property-read' => true, 'property-write' => true,
        'method' => true,
    ];

    /** @var callable(string): ?string Resolves a doc link target, such as `Library::borrow()`, to a symbol ID. */
    private $resolve;

    /**
     * Prepares to write docs whose links resolve through a callback.
     *
     * @param callable(string): ?string $resolve
     */
    public function __construct(callable $resolve)
    {
        $this->resolve = $resolve;
    }

    /**
     * Returns the doc of a parsed comment, or null when the comment holds no text.
     *
     * @return array<string, mixed>|null
     */
    public function doc(DocBlock $block): ?array
    {
        if (trim($block->raw) === '') {
            return null;
        }
        $blocks = $this->blocks($block->lines);
        $doc = [
            'raw' => $block->raw,
            'format' => 'javadoc',
            'summary' => $this->summary($block->lines),
            'description' => $blocks,
        ];
        $params = [];
        $typeParams = [];
        $throws = [];
        $examples = [];
        $see = [];
        $tags = [];
        foreach ($block->tags as $tag) {
            $name = strtolower($tag['name']);
            $body = $tag['body'];
            if (isset(self::SHAPING[$name]) || preg_match('/^(phpstan|psalm|phan)-/', $name) === 1) {
                continue;
            }
            switch ($name) {
                case 'param':
                    $p = DocBlock::typedName($body);
                    if ($p['name'] !== '') {
                        $params[$p['name']] = $this->inline($p['text']);
                    }
                    break;
                case 'return':
                case 'returns':
                    [, $text] = DocBlock::splitType($body);
                    if (trim($text) !== '' && !isset($doc['returns'])) {
                        $doc['returns'] = $this->inline($text);
                    }
                    break;
                case 'throws':
                case 'throw':
                    [$type, $text] = DocBlock::splitType($body);
                    $throws[] = ['type' => $type, 'text' => $this->inline($text)];
                    break;
                case 'deprecated':
                    $doc['deprecated'] = $this->inline($body);
                    break;
                case 'since':
                    $doc['since'] = preg_split('/\s+/', trim($body), 2)[0] ?? '';
                    break;
                case 'see':
                    [$target, $text] = DocBlock::splitType($body);
                    $see[] = trim($this->link($target, '') . ' ' . $this->inline($text));
                    break;
                case 'link':
                    [$target, $text] = DocBlock::splitType($body);
                    $see[] = $this->link($target, trim($text));
                    break;
                case 'example':
                    $examples[] = self::example($body);
                    break;
                case 'template':
                case 'template-covariant':
                case 'template-contravariant':
                    $parts = preg_split('/\s+/', trim($body), 2) ?: [''];
                    if ($parts[0] !== '') {
                        $typeParams[$parts[0]] = $this->inline($parts[1] ?? '');
                    }
                    break;
                default:
                    $tags[] = ['name' => $tag['name'], 'text' => $this->inline($body)];
            }
        }
        if ($params !== []) {
            $doc['params'] = $params;
        }
        if ($typeParams !== []) {
            $doc['typeParams'] = $typeParams;
        }
        if ($throws !== []) {
            $doc['throws'] = $throws;
        }
        if ($examples !== []) {
            $doc['examples'] = $examples;
        }
        if ($see !== []) {
            $doc['seeAlso'] = $see;
        }
        if ($tags !== []) {
            $doc['tags'] = $tags;
        }
        return self::order($doc);
    }

    /**
     * Returns the doc of a plain text, such as the text of a `@method` tag.
     *
     * @return array<string, mixed>|null
     */
    public function text(string $text): ?array
    {
        $text = trim($text);
        if ($text === '') {
            return null;
        }
        $lines = explode("\n", $text);
        return [
            'raw' => $text,
            'format' => 'javadoc',
            'summary' => $this->summary($lines),
            'description' => $this->blocks($lines),
        ];
    }

    /**
     * Puts a doc's fields in the order of the schema, so output stays stable.
     *
     * @param array<string, mixed> $doc
     * @return array<string, mixed>
     */
    private static function order(array $doc): array
    {
        $keys = ['raw', 'format', 'summary', 'description', 'params', 'typeParams', 'returns', 'throws', 'examples', 'seeAlso', 'deprecated', 'since', 'tags'];
        $out = [];
        foreach ($keys as $k) {
            if (array_key_exists($k, $doc)) {
                $out[$k] = $doc[$k];
            }
        }
        return $out;
    }

    /**
     * Returns the first sentence of the first paragraph, in the inline subset.
     *
     * @param list<string> $lines
     */
    private function summary(array $lines): string
    {
        $para = [];
        foreach ($lines as $line) {
            if (trim($line) === '') {
                if ($para !== []) {
                    break;
                }
                continue;
            }
            if ($para === [] && preg_match('/^\s*(```|~~~|<code>|#|[-*+] |\d+[.)] |>)/', $line) === 1) {
                return '';
            }
            $para[] = trim($line);
        }
        $text = implode(' ', $para);
        if (preg_match('/^(.*?[.!?])(?=\s|$)/s', self::maskCode($text), $m) === 1) {
            $text = substr($text, 0, strlen($m[1]));
        }
        return $this->inline($text);
    }

    /**
     * Hides the text inside backticks and braces, so a full stop there ends no sentence.
     */
    private static function maskCode(string $text): string
    {
        return preg_replace_callback('/`[^`]*`|\{@[^}]*\}/', fn ($m) => str_repeat('x', strlen($m[0])), $text) ?? $text;
    }

    /**
     * Splits description lines into the schema's blocks.
     *
     * @param list<string> $lines
     * @return list<array<string, mixed>>
     */
    private function blocks(array $lines): array
    {
        $out = [];
        $para = [];
        $list = null;
        $flush = function () use (&$out, &$para, &$list): void {
            if ($para !== []) {
                $out[] = ['type' => 'paragraph', 'text' => $this->inline(implode(' ', $para))];
                $para = [];
            }
            if ($list !== null) {
                $out[] = ['type' => 'list', 'ordered' => $list['ordered'], 'items' => array_map(fn ($i) => $this->inline($i), $list['items'])];
                $list = null;
            }
        };
        $n = count($lines);
        for ($i = 0; $i < $n; $i++) {
            $line = $lines[$i];
            $trim = trim($line);
            if (preg_match('/^\s*(```|~~~)\s*([\w+-]*)/', $line, $m) === 1) {
                $flush();
                $code = [];
                for ($i++; $i < $n && preg_match('/^\s*' . preg_quote($m[1], '/') . '\s*$/', $lines[$i]) !== 1; $i++) {
                    $code[] = $lines[$i];
                }
                $out[] = ['type' => 'code', 'code' => self::dedent($code), 'language' => $m[2] !== '' ? $m[2] : 'php'];
                continue;
            }
            if (preg_match('~^\s*<code>(.*)$~', $line, $m) === 1) {
                $flush();
                $code = [];
                $rest = $m[1];
                if (preg_match('~^(.*)</code>~', $rest, $mm) === 1) {
                    $out[] = ['type' => 'code', 'code' => trim($mm[1]), 'language' => 'php'];
                    continue;
                }
                if (trim($rest) !== '') {
                    $code[] = $rest;
                }
                for ($i++; $i < $n && preg_match('~</code>~', $lines[$i]) !== 1; $i++) {
                    $code[] = $lines[$i];
                }
                if ($i < $n) {
                    $before = (string) preg_replace('~</code>.*$~', '', $lines[$i]);
                    if (trim($before) !== '') {
                        $code[] = $before;
                    }
                }
                $out[] = ['type' => 'code', 'code' => self::dedent($code), 'language' => 'php'];
                continue;
            }
            if ($trim === '') {
                $flush();
                continue;
            }
            if (preg_match('/^(#{1,6})\s+(.*)$/', $trim, $m) === 1) {
                $flush();
                $out[] = ['type' => 'heading', 'level' => strlen($m[1]), 'text' => $this->inline(rtrim($m[2], ' #'))];
                continue;
            }
            if (preg_match('/^>\s?(.*)$/', $trim, $m) === 1) {
                $flush();
                $quote = [$m[1]];
                while ($i + 1 < $n && preg_match('/^\s*>\s?(.*)$/', $lines[$i + 1], $mm) === 1) {
                    $quote[] = $mm[1];
                    $i++;
                }
                $out[] = ['type' => 'quote', 'text' => $this->inline(implode(' ', $quote))];
                continue;
            }
            if (preg_match('/^([-*+]|\d+[.)])\s+(.*)$/', $trim, $m) === 1) {
                $ordered = !in_array($m[1], ['-', '*', '+'], true);
                if ($para !== [] || ($list !== null && $list['ordered'] !== $ordered)) {
                    $flush();
                }
                $list ??= ['ordered' => $ordered, 'items' => []];
                $list['items'][] = $m[2];
                continue;
            }
            if ($list !== null && preg_match('/^\s+/', $line) === 1) {
                $list['items'][count($list['items']) - 1] .= ' ' . $trim;
                continue;
            }
            if ($list !== null) {
                $flush();
            }
            $para[] = $trim;
        }
        $flush();
        return $out;
    }

    /**
     * Removes the indent that all lines of a code block share.
     *
     * @param list<string> $lines
     */
    private static function dedent(array $lines): string
    {
        $min = null;
        foreach ($lines as $line) {
            if (trim($line) === '') {
                continue;
            }
            $indent = strlen($line) - strlen(ltrim($line, ' '));
            $min = $min === null ? $indent : min($min, $indent);
        }
        $out = array_map(fn ($l) => (string) substr($l, (int) $min), $lines);
        return rtrim(implode("\n", $out));
    }

    /**
     * Parses an `@example` body: a first line as the title when more lines follow.
     *
     * @return array<string, string>
     */
    private static function example(string $body): array
    {
        $lines = explode("\n", rtrim($body));
        if (count($lines) > 1) {
            $title = trim(array_shift($lines));
            $ex = [];
            if ($title !== '') {
                $ex['title'] = $title;
            }
            $ex['code'] = self::dedent($lines);
            $ex['language'] = 'php';
            return $ex;
        }
        return ['code' => trim($body), 'language' => 'php'];
    }

    /**
     * Turns one doc link target into inline text: a web link, a symbol link
     * when the target resolves, else code.
     */
    private function link(string $target, string $label): string
    {
        $target = trim($target);
        if (preg_match('~^https?://~', $target) === 1) {
            return '[' . self::escape($label !== '' ? $label : $target) . '](' . $target . ')';
        }
        $id = ($this->resolve)($target);
        if ($id !== null) {
            return '[' . self::escape($label !== '' ? $label : $target) . '](sym:' . $id . ')';
        }
        if ($label !== '') {
            return self::escape($label) . ' (`' . $target . '`)';
        }
        return '`' . $target . '`';
    }

    /**
     * Turns running PHPDoc text into the inline subset: it keeps code spans,
     * emphasis and web links, turns `{@link}` and `{@see}` into links, and
     * escapes the rest.
     */
    public function inline(string $text): string
    {
        $text = trim(preg_replace('/\s+/', ' ', $text) ?? $text);
        $re = '~(`[^`]+`)|\{@(link|see|linkplain)\s+([^\s}]+)(?:\s+([^}]*))?\}|\{@inheritDoc\}|\[([^\]]+)\]\((https?://[^)\s]+)\)|(\*\*[^*\s][^*]*?\*\*)|(\*[^*\s][^*]*?\*)~i';
        $out = '';
        $offset = 0;
        while (preg_match($re, $text, $m, PREG_OFFSET_CAPTURE, $offset) === 1) {
            $start = $m[0][1];
            $out .= self::escape(substr($text, $offset, $start - $offset));
            if (($m[1][0] ?? '') !== '' && $m[1][1] >= 0) {
                $out .= $m[1][0];
            } elseif (isset($m[2]) && $m[2][1] >= 0) {
                $out .= $this->link($m[3][0], isset($m[4]) && $m[4][1] >= 0 ? trim($m[4][0]) : '');
            } elseif (isset($m[5]) && $m[5][1] >= 0) {
                $out .= '[' . self::escape($m[5][0]) . '](' . $m[6][0] . ')';
            } elseif (isset($m[7]) && $m[7][1] >= 0) {
                $out .= '**' . self::escape(substr($m[7][0], 2, -2)) . '**';
            } elseif (isset($m[8]) && $m[8][1] >= 0) {
                $out .= '*' . self::escape(substr($m[8][0], 1, -1)) . '*';
            }
            $offset = $start + strlen($m[0][0]);
        }
        $out .= self::escape(substr($text, $offset));
        return trim(preg_replace('/ {2,}/', ' ', $out) ?? $out);
    }

    /**
     * Escapes the characters that the inline subset reads as markup.
     */
    public static function escape(string $text): string
    {
        return addcslashes($text, '\\`*[]');
    }
}
