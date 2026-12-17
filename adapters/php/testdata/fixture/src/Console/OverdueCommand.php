<?php

/**
 * The artisan command that counts overdue loans.
 */

declare(strict_types=1);

namespace Lending\Console;

use Illuminate\Console\Command;
use Lending\Library;

/**
 * Prints how many loans ran past their due date.
 */
final class OverdueCommand extends Command
{
    /** The command's name and options, as artisan reads them. */
    protected $signature = 'lending:overdue {--days=14 : Days of grace}';

    /**
     * Counts the overdue loans.
     */
    public function handle(Library $library): int
    {
        $this->info((string) $library->overdue());
        return 0;
    }
}
