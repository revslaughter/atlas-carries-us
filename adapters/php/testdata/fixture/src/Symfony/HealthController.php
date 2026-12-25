<?php

/**
 * The health check, as an invokable Symfony controller.
 */

declare(strict_types=1);

namespace Lending\Symfony;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

/**
 * Answers that the service runs.
 */
#[Route('/health', methods: ['GET'])]
final class HealthController
{
    /**
     * Answers "ok".
     */
    public function __invoke(): Response
    {
        return new Response('ok');
    }
}
