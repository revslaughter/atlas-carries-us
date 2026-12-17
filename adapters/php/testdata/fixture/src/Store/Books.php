<?php

/**
 * The facade of the store.
 */

declare(strict_types=1);

namespace Lending\Store;

use Illuminate\Support\Facades\Facade;

/**
 * Gives static calls to the store that the container holds.
 *
 * @see MemoryStore
 */
final class Books extends Facade
{
    /**
     * Names the class behind the facade.
     */
    protected static function getFacadeAccessor(): string
    {
        return MemoryStore::class;
    }
}
