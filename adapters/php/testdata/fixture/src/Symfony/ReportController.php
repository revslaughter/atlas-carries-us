<?php

/**
 * The reports, as a Symfony controller.
 */

declare(strict_types=1);

namespace Lending\Symfony;

use Lending\Library;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

/**
 * Serves the reports of the library.
 */
#[Route('/reports')]
final class ReportController
{
    /**
     * Takes the library.
     */
    public function __construct(private Library $library)
    {
    }

    /**
     * Reports the overdue loans.
     */
    #[Route('/overdue', name: 'report_overdue', methods: ['GET'])]
    public function overdue(): Response
    {
        return new Response((string) $this->library->overdue());
    }

    /**
     * Reports the shelf, for GET and HEAD.
     */
    #[Route(path: '/shelf', methods: ['GET', 'HEAD'])]
    public function shelf(): Response
    {
        return new Response(implode("\n", $this->library->shelf()));
    }

    /**
     * Shows the catalog; config/routes.yaml routes to it.
     */
    public function catalog(): Response
    {
        return $this->shelf();
    }
}
