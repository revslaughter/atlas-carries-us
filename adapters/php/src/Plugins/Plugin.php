<?php

// The shape of an entry-point plugin of the PHP adapter.

declare(strict_types=1);

namespace Acu\Php\Plugins;

/**
 * Finds one framework's entry points and adds them to a Registry.
 */
interface Plugin
{
    /**
     * Finds the entry points and adds them, with the plugin's options from atlas.yaml.
     *
     * @param array<string, mixed> $options
     */
    public function run(Registry $reg, array $options): void;
}
