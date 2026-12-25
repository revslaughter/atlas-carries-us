<?php

// Small invented projects for the PHP adapter's tests: each one lives in a
// temporary folder while the adapter maps it.

declare(strict_types=1);

use Acu\Php\Extract;

/**
 * Maps projects that a test gives as texts.
 */
final class TempProject
{
    /**
     * Writes a project to a temporary folder, calls a function with the
     * folder, removes the folder and returns the function's result.
     *
     * @template T
     * @param array<string, string> $files The text of each file, by path.
     * @param callable(string): T $use
     * @return T
     */
    public static function with(array $files, callable $use): mixed
    {
        $root = sys_get_temp_dir() . '/acu-php-' . bin2hex(random_bytes(8));
        mkdir($root);
        try {
            foreach ($files as $path => $text) {
                if (!is_dir(dirname($root . '/' . $path))) {
                    mkdir(dirname($root . '/' . $path), 0777, true);
                }
                file_put_contents($root . '/' . $path, $text);
            }
            return $use($root);
        } finally {
            self::remove($root);
        }
    }

    /**
     * Maps a project of PHP files with every plugin.
     *
     * @param array<string, string> $files The PHP code of each file, without its opening tag, by path.
     * @return array<string, mixed>
     */
    public static function map(array $files): array
    {
        return self::with(array_map(fn (string $code): string => "<?php\n" . $code, $files), fn (string $root): array => Extract::run([
            'protocol' => 1,
            'root' => $root,
            'entryPoints' => [['plugin' => 'laravel'], ['plugin' => 'symfony'], ['plugin' => 'wordpress']],
        ]));
    }

    /**
     * Returns the edges of one kind that start at a symbol, by the ID of
     * the thing used, with the confidence of each.
     *
     * @param array<string, mixed> $doc
     * @return array<string, string>
     */
    public static function edges(array $doc, string $from, string $kind): array
    {
        $out = [];
        foreach ($doc['edges'] as $e) {
            if ($e['from'] === $from && $e['kind'] === $kind) {
                $out[$e['to']] = $e['confidence'];
            }
        }
        ksort($out, SORT_STRING);
        return $out;
    }

    /**
     * Returns the handler of each entry point, by the entry point's name.
     *
     * @param array<string, mixed> $doc
     * @return array<string, string>
     */
    public static function handlers(array $doc): array
    {
        $out = array_column($doc['entryPoints'] ?? [], 'handler', 'name');
        ksort($out, SORT_STRING);
        return $out;
    }

    /**
     * Returns the notes of a run as one text.
     *
     * @param array<string, mixed> $doc
     */
    public static function notes(array $doc): string
    {
        return implode("\n", $doc['meta']['adapters'][0]['notes']);
    }

    /**
     * Removes a folder and all in it, links included.
     */
    private static function remove(string $dir): void
    {
        foreach (array_diff(scandir($dir) ?: [], ['.', '..']) as $name) {
            $path = $dir . '/' . $name;
            if (is_dir($path) && !is_link($path)) {
                self::remove($path);
            } else {
                unlink($path);
            }
        }
        rmdir($dir);
    }
}
