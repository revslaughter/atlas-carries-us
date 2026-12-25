<?php

/**
 * The web pages of the members.
 */

declare(strict_types=1);

namespace Lending\Http\Controllers;

use Lending\Domain\Member;

/**
 * Lists and shows members.
 */
final class MemberController
{
    /**
     * Lists the members' names.
     *
     * @return list<string>
     */
    public function list(): array
    {
        return [];
    }

    /**
     * Shows one member's name.
     */
    public function show(Member $member): string
    {
        return $member->displayName();
    }
}
