<?php

/**
 * The attribute that marks a class whose actions an audit records.
 */

declare(strict_types=1);

namespace Lending;

/**
 * Marks a class whose actions the audit log records.
 */
#[\Attribute(\Attribute::TARGET_CLASS)]
final class Audited
{
}
