<?php

// Runs the PHP adapter: reads a protocol-1 request from standard input, or
// takes flags for a run by hand, and writes one document to standard
// output. Messages go to standard error.

declare(strict_types=1);

namespace Acu\Php;

use Acu\Php\Plugins\Registry;
use Acu\Php\Plugins\UnknownPlugin;

/**
 * The command line of acu-adapter-php.
 */
final class Main
{
    /**
     * Runs the adapter with the program's arguments and returns the exit code.
     *
     * @param list<string> $argv
     */
    public static function run(array $argv): int
    {
        $flags = self::flags(array_slice($argv, 1));
        if ($flags === null) {
            return 2;
        }
        if (isset($flags['help'])) {
            fwrite(STDOUT, self::help());
            return 0;
        }
        if (isset($flags['root'])) {
            $request = [
                'protocol' => 1,
                'root' => $flags['root'][0],
                'repoRoot' => $flags['repo-root'][0] ?? $flags['root'][0],
                'include' => $flags['include'] ?? [],
                'exclude' => $flags['exclude'] ?? [],
                'tests' => $flags['tests'] ?? [],
                'entryPoints' => array_map(fn ($p) => ['plugin' => $p], $flags['plugin'] ?? []),
            ];
        } else {
            $input = stream_get_contents(STDIN);
            $request = json_decode((string) $input, true);
            if (!is_array($request)) {
                self::say('standard input holds no JSON request (' . json_last_error_msg() . '); pipe a protocol-1 request, or pass --root');
                return 2;
            }
        }
        if (($request['protocol'] ?? null) !== 1) {
            self::say('the request speaks protocol ' . json_encode($request['protocol'] ?? null) . '; this adapter speaks protocol 1 only');
            return 2;
        }
        $root = (string) ($request['root'] ?? '.');
        if (!is_dir($root)) {
            self::say("the root $root is no folder; pass the folder that holds the code");
            return 1;
        }
        try {
            $doc = Extract::run($request);
        } catch (UnknownPlugin | BadOption $e) {
            self::say($e->getMessage());
            return 2;
        }
        $doc['meta']['generated'] = gmdate('Y-m-d\TH:i:s\Z');
        $text = Json::encode($doc);
        if (isset($flags['out'])) {
            if (@file_put_contents($flags['out'][0], $text) === false) {
                self::say('cannot write ' . $flags['out'][0] . '; check the folder, then run again');
                return 1;
            }
            return 0;
        }
        fwrite(STDOUT, $text);
        return 0;
    }

    /**
     * Writes a message to standard error, with the program's name in front.
     */
    public static function say(string $message): void
    {
        fwrite(STDERR, Extract::NAME . ': ' . $message . ".\n");
    }

    /**
     * Parses `--name value` and `--name=value` flags; repeated flags collect.
     *
     * @param list<string> $args
     * @return array<string, list<string>>|null
     */
    private static function flags(array $args): ?array
    {
        $known = ['root', 'repo-root', 'include', 'exclude', 'tests', 'plugin', 'out'];
        $out = [];
        for ($i = 0; $i < count($args); $i++) {
            $a = $args[$i];
            if ($a === '-help' || $a === '--help' || $a === '-h') {
                $out['help'] = [''];
                continue;
            }
            if (!str_starts_with($a, '--')) {
                self::say("the argument $a is no flag; run with --help to see the flags");
                return null;
            }
            $name = substr($a, 2);
            $value = null;
            if (str_contains($name, '=')) {
                [$name, $value] = explode('=', $name, 2);
            }
            if (!in_array($name, $known, true)) {
                self::say("the flag --$name is unknown; run with --help to see the flags");
                return null;
            }
            if ($value === null) {
                if (!isset($args[$i + 1])) {
                    self::say("the flag --$name needs a value");
                    return null;
                }
                $value = $args[++$i];
            }
            $out[$name][] = $value;
        }
        return $out;
    }

    /**
     * Returns the help text: the flags, the plugins and the limits.
     */
    public static function help(): string
    {
        $lines = [
            'Usage: acu-adapter-php [flags] < request.json',
            '',
            'Reads PHP code and writes an Atlas Carries Us document. Without --root, it reads a',
            'protocol-1 request from standard input (docs/adapters.md).',
            '',
            'Flags:',
            '  --root DIR        the folder to read',
            '  --repo-root DIR   the repository root; paths in the output start there (default: --root)',
            '  --include GLOB    a glob of files to read (repeatable)',
            '  --exclude GLOB    a glob of files to leave out (repeatable)',
            '  --tests GLOB      a glob of test files (repeatable)',
            '  --plugin NAME     an entry-point plugin to run (repeatable)',
            '  --out FILE        write the document to this file instead of standard output',
            '',
            'Plugins: ' . implode(', ', array_keys(Registry::KNOWN)) . '.',
            '',
            'Limits:',
        ];
        foreach (Extract::LIMITS as $i => $limit) {
            $lines[] = '  ' . ($i + 1) . '. ' . $limit;
        }
        return implode("\n", $lines) . "\n";
    }
}
