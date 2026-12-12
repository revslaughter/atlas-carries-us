<?php

// One type as the code or a PHPDoc tag writes it, with the class names it
// mentions and the one class that a value of it holds, when it holds one.

declare(strict_types=1);

namespace Acu\Php;

/**
 * Holds a parsed type: its text, the classes it names, and what the
 * resolver may use to type a value.
 */
final class Type
{
    /** The marker for `static` and `$this`, which take the receiver's class. */
    public const RECEIVER = '@receiver';

    /** The type as written. */
    public string $text;

    /** @var list<string> Fully qualified class names that the type mentions, in order, each once. */
    public array $names = [];

    /** The one class of a value of this type, `null` and `false` left out; or RECEIVER. */
    public ?string $single = null;

    /** The class of each element, when the type lists or iterates values of one class. */
    public ?string $elem = null;

    /**
     * Holds the text of a type; the parser fills the rest.
     */
    public function __construct(string $text)
    {
        $this->text = $text;
    }
}
