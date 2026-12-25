<?php

// Tests of the PHPDoc reader: the summary, the blocks, the tags and the
// inline text with its links.

declare(strict_types=1);

use Acu\Php\DocBlock;
use Acu\Php\DocFormat;

$links = new DocFormat(fn (string $t) => in_array($t, ['Library', 'Library::borrow()'], true) ? 'php:Lending#' . str_replace(['::', '()'], ['.', ''], $t) : null);

return [
    'a summary ends at the first full stop that a space follows' => function () use ($links) {
        $doc = $links->doc(new DocBlock("/**\n * Lends a book, e.g. to a member. Then it saves it.\n */"));
        Assert::same('Lends a book, e.g.', $doc['summary'], 'The summary stops at the first ". "');
    },
    'a full stop inside code ends no sentence' => function () use ($links) {
        $doc = $links->doc(new DocBlock('/** Reads `config.php` and returns it. More. */'));
        Assert::same('Reads `config.php` and returns it.', $doc['summary'], 'The summary keeps the code span whole');
    },
    'the description splits into paragraphs, lists and code' => function () use ($links) {
        $text = "/**\n * First line\n * goes on.\n *\n * - one\n * - two\n *\n * ```php\n * \$x = 1;\n * ```\n *\n * <code>\n * echo 2;\n * </code>\n */";
        $doc = $links->doc(new DocBlock($text));
        Assert::same([
            ['type' => 'paragraph', 'text' => 'First line goes on.'],
            ['type' => 'list', 'ordered' => false, 'items' => ['one', 'two']],
            ['type' => 'code', 'code' => '$x = 1;', 'language' => 'php'],
            ['type' => 'code', 'code' => 'echo 2;', 'language' => 'php'],
        ], $doc['description'], 'The blocks follow the text');
    },
    'tags fill params, returns, throws, deprecated, since and see' => function () use ($links) {
        $text = "/**\n * Lends.\n *\n * @param BookId \$id The book.\n * @param array<int, string> \$tags Its tags.\n * @return Loan The new loan.\n * @throws NotOnShelf When it is out.\n * @deprecated Use {@see Library::borrow()}.\n * @since 1.2.0\n * @see Library\n * @link https://example.com/docs The manual\n * @internal\n */";
        $doc = $links->doc(new DocBlock($text));
        Assert::same(['$id' => 'The book.', '$tags' => 'Its tags.'], $doc['params'], 'Each @param fills params by its $name');
        Assert::same('The new loan.', $doc['returns'], '@return fills returns');
        Assert::same([['type' => 'NotOnShelf', 'text' => 'When it is out.']], $doc['throws'], '@throws fills throws');
        Assert::same('Use [Library::borrow()](sym:php:Lending#Library.borrow).', $doc['deprecated'], '@deprecated links its {@see}');
        Assert::same('1.2.0', $doc['since'], '@since fills since');
        Assert::same(['[Library](sym:php:Lending#Library)', '[The manual](https://example.com/docs)'], $doc['seeAlso'], '@see and @link fill seeAlso');
        Assert::same([['name' => 'internal', 'text' => '']], $doc['tags'], 'Other tags go to tags');
        Assert::same('javadoc', $doc['format'], 'PHPDoc takes the format javadoc');
    },
    'inline text escapes markup and keeps code, emphasis and links' => function () use ($links) {
        Assert::same('a \\[b\\] `c*d` *e* [x](https://x.org) see `Unknown`', $links->inline('a [b] `c*d` *e* [x](https://x.org) see {@see Unknown}'), 'Inline text keeps the subset');
    },
    'a tag with a type that holds spaces splits after the type' => function () {
        Assert::same(['array<int, Book>', '$books The books.'], DocBlock::splitType('array<int, Book> $books The books.'), 'The type keeps its spaces inside <>');
        Assert::same(['Book | null', 'The book.'], DocBlock::splitType('Book | null The book.'), 'A union keeps its spaces around |');
        Assert::same(['type' => '', 'name' => '$x', 'text' => 'X.'], DocBlock::typedName('$x X.'), 'A @param may leave out the type');
    },
    'a tag in a fenced block stays text' => function () {
        $block = new DocBlock("/**\n * Shows a tag.\n *\n * ```\n * @param x\n * ```\n */");
        Assert::same([], $block->tags, 'No tag starts inside a fence');
    },
    'the markers and stars go from raw' => function () {
        Assert::same("One.\n\nTwo.", DocBlock::strip("/**\n   * One.\n   *\n   * Two.\n   */"), 'raw holds the text without markers');
        Assert::same('One line.', DocBlock::strip('/** One line. */'), 'A one-line comment keeps its text');
    },
    'text outside ASCII splits no line' => function () use ($links) {
        $doc = $links->doc(new DocBlock("/**\r\n * Åsa keeps the ledger. Są też х и ✅.\r\n *\r\n * @return Loan Ślad Å.\r\n */"));
        Assert::same('Åsa keeps the ledger.', $doc['summary'], 'The summary keeps its characters');
        Assert::same([['type' => 'paragraph', 'text' => 'Åsa keeps the ledger. Są też х и ✅.']], $doc['description'], 'The description stays one paragraph');
        Assert::same('Ślad Å.', $doc['returns'], 'A tag keeps its characters');
    },
];
