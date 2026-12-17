<?php

/**
 * A member of the library, kept by Eloquent.
 */

declare(strict_types=1);

namespace Lending\Domain;

use Illuminate\Database\Eloquent\Model;

/**
 * A person who may borrow books.
 *
 * Eloquent fills the fields from the database, so the class declares them
 * as tags.
 *
 * @property int $id
 * @property string $name The name on the card.
 * @property-read string $email
 * @method static Member|null findByEmail(string $email) Finds a member by mail.
 * @method bool save(array $options = [])
 */
class Member extends Model
{
    /** The table that holds the members. */
    protected $table = 'members';

    /**
     * Returns the name to show, with the mail when the name is empty.
     */
    public function displayName(): string
    {
        return $this->name !== '' ? $this->name : $this->email;
    }
}
