<?php

// Visits the nodes of a syntax tree in source order, with the option to
// stay out of nested declarations, which make symbols of their own.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Node;

/**
 * Walks syntax trees depth first.
 */
final class Walk
{
    /**
     * Calls a function on every node under the roots, parents before
     * children. It skips named functions and classes inside the roots, and
     * anonymous classes, so their code counts for no one.
     *
     * @param Node|list<Node>|null $roots
     * @param callable(Node): void $visit
     */
    public static function nodes(Node|array|null $roots, callable $visit): void
    {
        if ($roots === null) {
            return;
        }
        $stack = is_array($roots) ? array_reverse($roots) : [$roots];
        while ($stack !== []) {
            $node = array_pop($stack);
            if (!$node instanceof Node) {
                continue;
            }
            if ($node instanceof Node\Stmt\ClassLike || $node instanceof Node\Stmt\Function_) {
                continue;
            }
            $visit($node);
            $children = [];
            foreach ($node->getSubNodeNames() as $name) {
                $sub = $node->$name;
                if ($sub instanceof Node) {
                    $children[] = $sub;
                } elseif (is_array($sub)) {
                    foreach ($sub as $item) {
                        if ($item instanceof Node) {
                            $children[] = $item;
                        }
                    }
                }
            }
            for ($i = count($children) - 1; $i >= 0; $i--) {
                $stack[] = $children[$i];
            }
        }
    }
}
