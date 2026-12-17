<?php

/**
 * Things with a label for people.
 */

declare(strict_types=1);

namespace Lending\Domain;

/**
 * Gives a label that a page can show.
 */
interface Labelled
{
    /**
     * Returns the label.
     */
    public function label(): string;
}
