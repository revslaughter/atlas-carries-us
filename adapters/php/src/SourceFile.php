<?php

// One PHP file that the adapter read: its path, its source, its syntax tree
// and the unit it belongs to.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node;

/**
 * Holds one parsed file and what the index learned about it.
 */
final class SourceFile
{
    /** @var list<Node\Stmt> The file's statements, with names resolved. */
    public array $stmts = [];

    /** The namespace of the file's first namespace block; empty for the global namespace. */
    public string $ns = '';

    /** The ID of the unit that holds the file. */
    public string $unit = '';

    /** The file's own doc comment, as written, if any. */
    public ?string $doc = null;

    /** The scope of names for code outside any namespace block, and for the first block. */
    public ?NameCtx $ctx = null;

    /** @var list<array{0: string, 1: string, 2: int}> Each name that a `use` statement imports: its kind (class, function, const), its fully qualified name and its line. */
    public array $uses = [];

    /**
     * Holds a file's paths and source.
     *
     * @param string $path The path relative to the repository root.
     * @param string $rel The path relative to the root that the adapter reads.
     * @param bool $isTest True when the file matches the test globs; it stays off the map.
     */
    public function __construct(
        /** The path from the repository root. */
        public string $path,
        /** The path from the root that the run maps. */
        public string $rel,
        /** The text of the file. */
        public string $code,
        /** True when the file matches the test globs. */
        public bool $isTest,
    ) {
    }

    /**
     * Returns the source text of a node, as written.
     */
    public function text(Node $node): string
    {
        $start = $node->getStartFilePos();
        $end = $node->getEndFilePos();
        if ($start < 0 || $end < $start) {
            return '';
        }
        return substr($this->code, $start, $end - $start + 1);
    }

    /**
     * Returns the source text between two byte offsets, end included.
     */
    public function slice(int $start, int $end): string
    {
        return $end < $start ? '' : substr($this->code, $start, $end - $start + 1);
    }
}
