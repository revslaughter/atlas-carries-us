<?php

/**
 * The WordPress hooks of the library.
 */

declare(strict_types=1);

namespace Lending\WordPress;

use Lending\Library;

/**
 * Adds the shelf to WordPress pages.
 */
final class Hooks
{
    /**
     * Registers the hooks of this class.
     */
    public function register(): void
    {
        add_action('wp_footer', [$this, 'footer']);
        add_filter('the_title', function (string $title): string {
            return trim($title);
        });
        add_filter('the_excerpt', [self::class, 'append']);
        add_filter('comment_text', __CLASS__ . '::append');
        add_filter('widget_text', self::append(...));
    }

    /**
     * Prints the shelf in the page's footer.
     */
    public function footer(): void
    {
        echo implode(', ', Library::demo(['Dune'])->shelf());
    }

    /**
     * Adds the shelf to a post's text.
     */
    public static function append(string $content): string
    {
        return $content . "\n" . implode(', ', Library::open()->shelf());
    }
}
