<?php

// Finds and parses the PHP files that a request names, and reads the
// Composer package around them. It never includes or runs the files.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Error;
use PhpParser\NodeTraverser;
use PhpParser\NodeVisitor\NameResolver;
use PhpParser\Parser;
use PhpParser\ParserFactory;
use PhpParser\PhpVersion;

/**
 * Holds the files of one root and the facts of its `composer.json`.
 */
final class Project
{
    /** @var list<string> The test globs when the request names none. */
    public const DEFAULT_TESTS = ['tests/**', '**/tests/**', '**/*Test.php'];

    /** @var array<string, true> Folder names that the adapter never enters. */
    private const SKIP_DIRS = ['vendor' => true, 'node_modules' => true];

    /** @var array<string, true> Folders, relative to the root, that hold generated PHP. */
    private const SKIP_PATHS = ['storage' => true, 'bootstrap/cache' => true];

    /** The oldest PHP version that the option `phpVersion` takes. */
    private const OLDEST_PHP = '7.0';

    /** The newest PHP version that the option `phpVersion` takes. */
    private const NEWEST_PHP = '8.6';

    /** The absolute repository root. */
    public string $repoRoot;

    /** The absolute folder that the adapter reads. */
    public string $root;

    /** The Composer package's name, or the root folder's name. */
    public string $package;

    /** The path of `composer.json` relative to the repository root, if it exists. */
    public ?string $composer = null;

    /** @var list<string> The namespace prefixes of the PSR-4 rules, each ending in a backslash. */
    public array $prefixes = [];

    /** @var list<SourceFile> The parsed files, sorted by path. */
    public array $files = [];

    /** @var list<string> Files and folders that stay out, each with its reason. */
    public array $skipped = [];

    /**
     * Reads every file that the request allows.
     *
     * @param list<string> $include
     * @param list<string> $exclude
     * @param list<string> $tests
     * @param mixed $phpVersion The option `phpVersion` as the request holds it.
     * @throws BadOption When `phpVersion` names no version that the parser reads.
     */
    public function __construct(string $repoRoot, string $root, array $include, array $exclude, array $tests, mixed $phpVersion)
    {
        $this->repoRoot = rtrim(str_replace('\\', '/', $repoRoot), '/');
        $this->root = rtrim(str_replace('\\', '/', $root), '/');
        $this->readComposer();
        $parser = self::parser($phpVersion);
        $traverser = new NodeTraverser(new NameResolver(null, ['preserveOriginalNames' => true, 'replaceNodes' => true]));
        $tests = $tests !== [] ? $tests : self::DEFAULT_TESTS;
        foreach ($this->find($include, $exclude) as $rel) {
            $code = $this->read($this->root . '/' . $rel);
            if ($code === null) {
                continue;
            }
            $file = new SourceFile($this->relToRepo($this->root . '/' . $rel), $rel, $code, Glob::any($rel, $tests));
            try {
                // The name resolver throws too, for code such as two `use` statements for one name.
                $file->stmts = $traverser->traverse($parser->parse($code) ?? []);
            } catch (Error $e) {
                $this->skipped[] = $file->path . ' (line ' . max(1, $e->getStartLine()) . ': ' . $e->getRawMessage() . ')';
                continue;
            }
            $this->files[] = $file;
        }
    }

    /**
     * Returns the parser for a PHP version such as "7.4", or for the newest grammar.
     *
     * @throws BadOption When the value is no version from 7.0 to 8.6 in a string.
     */
    private static function parser(mixed $version): Parser
    {
        $factory = new ParserFactory();
        if ($version === null || $version === '') {
            return $factory->createForNewestSupportedVersion();
        }
        if (!is_string($version) || preg_match('/^\d+\.\d+$/D', $version) !== 1
            || version_compare($version, self::OLDEST_PHP, '<') || version_compare($version, self::NEWEST_PHP, '>')) {
            throw new BadOption('the option phpVersion is ' . json_encode($version, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_PRESERVE_ZERO_FRACTION)
                . '; give a version from "' . self::OLDEST_PHP . '" to "' . self::NEWEST_PHP
                . '" in quotes, such as "7.4", or leave the option out for the newest grammar');
        }
        return $factory->createForVersion(PhpVersion::fromString($version));
    }

    /**
     * Returns the text of a file, or null when nobody can read it; such a
     * file goes to the skipped ones with the reason.
     */
    public function read(string $abs): ?string
    {
        $text = is_file($abs) && is_readable($abs) ? file_get_contents($abs) : false;
        if ($text !== false) {
            return $text;
        }
        $reason = match (true) {
            is_link($abs) && !file_exists($abs) => 'a link to a file that does not exist',
            !is_file($abs) => 'no regular file',
            default => 'the adapter cannot read the file',
        };
        $this->skipped[] = $this->relToRepo($abs) . ' (' . $reason . ')';
        return null;
    }

    /**
     * Returns a path relative to the repository root, with forward slashes.
     */
    public function relToRepo(string $abs): string
    {
        $abs = str_replace('\\', '/', $abs);
        if ($abs === $this->repoRoot) {
            return '.';
        }
        if (str_starts_with($abs, $this->repoRoot . '/')) {
            return substr($abs, strlen($this->repoRoot) + 1);
        }
        return $abs;
    }

    /**
     * Reads the package's name and its PSR-4 prefixes from `composer.json`.
     */
    private function readComposer(): void
    {
        $this->package = basename($this->root);
        $path = $this->root . '/composer.json';
        if (!is_file($path)) {
            return;
        }
        $this->composer = $this->relToRepo($path);
        $data = json_decode((string) $this->read($path), true);
        if (!is_array($data)) {
            return;
        }
        if (is_string($data['name'] ?? null) && $data['name'] !== '') {
            $this->package = $data['name'];
        }
        foreach (['autoload', 'autoload-dev'] as $section) {
            foreach (array_keys($data[$section]['psr-4'] ?? []) as $prefix) {
                if (is_string($prefix) && $prefix !== '') {
                    $this->prefixes[] = rtrim($prefix, '\\') . '\\';
                }
            }
        }
        sort($this->prefixes);
    }

    /**
     * Lists the `.php` files under the root that the request allows, relative to the root.
     *
     * @param list<string> $include
     * @param list<string> $exclude
     * @return list<string>
     */
    private function find(array $include, array $exclude): array
    {
        $out = [];
        $stack = [''];
        while ($stack !== []) {
            $dir = array_pop($stack);
            $abs = $dir === '' ? $this->root : $this->root . '/' . $dir;
            $names = is_readable($abs) ? scandir($abs) : false;
            if ($names === false) {
                $this->skipped[] = $this->relToRepo($abs) . ' (the adapter cannot read the folder)';
                continue;
            }
            sort($names, SORT_STRING);
            foreach ($names as $name) {
                if ($name === '.' || $name === '..') {
                    continue;
                }
                $rel = $dir === '' ? $name : $dir . '/' . $name;
                $path = $abs . '/' . $name;
                if (is_dir($path)) {
                    if ($name[0] === '.' || isset(self::SKIP_DIRS[$name]) || isset(self::SKIP_PATHS[$rel]) || is_link($path)) {
                        continue;
                    }
                    if ($exclude !== [] && Glob::any($rel, $exclude)) {
                        continue;
                    }
                    $stack[] = $rel;
                    continue;
                }
                if (!str_ends_with($name, '.php') || str_ends_with($name, '.blade.php')) {
                    continue;
                }
                if ($include !== [] && !Glob::any($rel, $include)) {
                    continue;
                }
                if ($exclude !== [] && Glob::any($rel, $exclude)) {
                    continue;
                }
                $out[] = $rel;
            }
        }
        sort($out, SORT_STRING);
        return $out;
    }

    /**
     * Reports whether a fully qualified class name falls under a PSR-4 prefix of the package.
     */
    public function owns(string $fqn): bool
    {
        foreach ($this->prefixes as $prefix) {
            if (str_starts_with($fqn . '\\', $prefix)) {
                return true;
            }
        }
        return false;
    }
}
