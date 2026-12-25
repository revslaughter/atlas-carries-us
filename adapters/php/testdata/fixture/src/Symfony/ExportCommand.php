<?php

/**
 * The console command that exports the shelf.
 */

declare(strict_types=1);

namespace Lending\Symfony;

use Lending\Library;
use Symfony\Component\Console\Attribute\AsCommand;
use Symfony\Component\Console\Command\Command;
use Symfony\Component\Console\Input\InputInterface;
use Symfony\Component\Console\Output\OutputInterface;

/**
 * Writes the titles on the shelf, one per line.
 */
#[AsCommand(name: 'lending:export', description: 'Exports the shelf.')]
final class ExportCommand extends Command
{
    /**
     * Takes the library.
     */
    public function __construct(private Library $library)
    {
        parent::__construct();
    }

    /**
     * Writes the titles.
     */
    protected function execute(InputInterface $input, OutputInterface $output): int
    {
        foreach ($this->library->shelf() as $title) {
            $output->writeln($title);
        }
        return Command::SUCCESS;
    }
}
