<?php

/**
 * Plugin Name: Lending
 * Description: Shows the shelf of the lending library in WordPress.
 */

use Lending\WordPress\Hooks;

add_action('init', 'lending_init');
add_filter('the_content', [Hooks::class, 'append']);
add_action('admin_menu', function () {
    lending_init();
});

/**
 * Registers the plugin's hooks when WordPress starts.
 */
function lending_init(): void
{
    (new Hooks())->register();
}
