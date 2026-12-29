<?php

// The symfony plugin: routes from #[Route] attributes and from YAML route
// files, and console commands with #[AsCommand].

declare(strict_types=1);

namespace Acu\Php\Plugins;

use Acu\Php\SourceFile;
use Acu\Php\Sym;
use Acu\Php\Yaml;
use PhpParser\Node;
use PhpParser\Node\Expr;

/**
 * Finds Symfony's HTTP routes and console commands.
 */
final class Symfony implements Plugin
{
    /** @var list<string> Lower-case names of the Route attribute. */
    private const ROUTE = [
        'symfony\component\routing\attribute\route',
        'symfony\component\routing\annotation\route',
    ];

    /** Lower-case name of the AsCommand attribute. */
    private const COMMAND = 'symfony\component\console\attribute\ascommand';

    /** The registry that collects the entry points. */
    private Registry $reg;

    /**
     * Finds the routes and commands of every mapped class and route file.
     */
    public function run(Registry $reg, array $options): void
    {
        $this->reg = $reg;
        foreach ($reg->r->index->syms as $s) {
            if ($s->kind === 'class' && $s->node instanceof Node\Stmt\Class_) {
                $this->controller($s);
                $this->command($s);
            }
        }
        foreach ($this->routeFiles() as $rel) {
            $this->yaml($rel);
        }
    }

    /**
     * Returns the attributes of one name on a node, as their argument lists.
     *
     * @param list<string> $names Lower-case fully qualified names.
     * @return list<array{args: array<Node\Arg>, line: int}>
     */
    private static function attributes(Node $node, array $names): array
    {
        $out = [];
        foreach ($node->attrGroups ?? [] as $g) {
            foreach ($g->attrs as $a) {
                if (in_array(strtolower($a->name->toString()), $names, true)) {
                    $out[] = ['args' => $a->args, 'line' => $a->getStartLine()];
                }
            }
        }
        return $out;
    }

    /**
     * Returns the path and the HTTP methods of a Route attribute, and
     * whether it lists a method that the plugin cannot read. A route without
     * a path has the empty path; a path that the plugin cannot read, such as
     * a constant or a list by locale, gives null.
     *
     * @param array<Node\Arg> $args
     * @return array{0: ?string, 1: list<string>, 2: bool}
     */
    private static function route(array $args): array
    {
        [$methods, $unread] = Registry::httpMethods(Registry::arg($args, 6, 'methods'));
        $path = Registry::arg($args, 0, 'path');
        $absent = $path === null || ($path instanceof Expr\ConstFetch && strtolower($path->name->toString()) === 'null');
        return [$absent ? '' : Registry::string($path), $methods, $unread];
    }

    /**
     * Adds the routes of a controller class: each method's #[Route], under
     * the class's #[Route] prefix and with the class's HTTP methods added,
     * or the class's own route to `__invoke`.
     */
    private function controller(Sym $cls): void
    {
        $prefix = '';
        $shared = [];
        $sharedUnread = false;
        $classRoutes = self::attributes($cls->node, self::ROUTE);
        if ($classRoutes !== []) {
            [$prefix, $shared, $sharedUnread] = self::route($classRoutes[0]['args']);
        }
        $found = false;
        foreach ($cls->methods as $m) {
            if ($m->magic || $m->node === null) {
                continue;
            }
            foreach (self::attributes($m->node, self::ROUTE) as $attr) {
                [$path, $methods, $unread] = self::route($attr['args']);
                $found = true;
                if ($path === null || $prefix === null) {
                    $this->unreadPath();
                    continue;
                }
                $this->add(Registry::join([$prefix, $path]), [...$shared, ...$methods], $m, $cls->file, $attr['line'], $sharedUnread || $unread);
            }
        }
        if (!$found && $classRoutes !== []) {
            $invoke = $cls->methods['__invoke'] ?? null;
            if ($invoke !== null) {
                [$path, $methods, $unread] = self::route($classRoutes[0]['args']);
                if ($path === null) {
                    $this->unreadPath();
                } else {
                    $this->add(Registry::join([$path]), $methods, $invoke, $cls->file, $classRoutes[0]['line'], $unread);
                }
            }
        }
    }

    /**
     * Counts a route whose path, or whose class's path, the plugin cannot read.
     */
    private function unreadPath(): void
    {
        $this->reg->miss('Symfony routes whose path the symfony plugin cannot read, such as a constant or a list of paths by locale, stay out: %d.');
    }

    /**
     * Adds one route per HTTP method, each once; a route without methods answers any.
     *
     * @param list<string> $methods
     * @param bool $unread True when the route lists a method that the plugin cannot read; it never answers any then.
     */
    private function add(string $path, array $methods, Sym $handler, SourceFile $f, int $line, bool $unread = false): void
    {
        if ($unread) {
            $this->reg->miss('Symfony routes list an HTTP method that the symfony plugin cannot read, such as a constant of the project; that method stays out, and so does a route with no other: %d.');
            if ($methods === []) {
                return;
            }
        }
        foreach ($methods !== [] ? array_unique($methods) : ['ANY'] as $method) {
            $this->reg->add('symfony', 'http', $method . ' ' . $path, $handler->id, null, $f, $line, ['method' => $method, 'path' => $path]);
        }
    }

    /**
     * Adds a console command that #[AsCommand] names, served by `__invoke`
     * or `execute`.
     */
    private function command(Sym $cls): void
    {
        foreach (self::attributes($cls->node, [self::COMMAND]) as $attr) {
            $name = Registry::string(Registry::arg($attr['args'], 0, 'name'));
            $handler = $this->reg->r->method($cls->fqn, '__invoke') ?? $this->reg->r->method($cls->fqn, 'execute');
            if ($name === null || $handler === null) {
                continue;
            }
            $this->reg->add('symfony', 'cli', $name, $handler->id, null, $cls->file, $attr['line']);
        }
    }

    /**
     * Lists the YAML route files under the root: `config/routes.yaml` and
     * `config/routes/**`, relative to the root.
     *
     * @return list<string>
     */
    private function routeFiles(): array
    {
        $root = $this->reg->p->root;
        $out = [];
        foreach (['config/routes.yaml', 'config/routes.yml'] as $rel) {
            if (is_file($root . '/' . $rel)) {
                $out[] = $rel;
            }
        }
        $dir = $root . '/config/routes';
        if (is_dir($dir) && !is_readable($dir)) {
            $this->reg->p->skipped[] = $this->reg->p->relToRepo($dir) . ' (the adapter cannot read the folder)';
        } elseif (is_dir($dir)) {
            $it = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS), \RecursiveIteratorIterator::LEAVES_ONLY, \RecursiveIteratorIterator::CATCH_GET_CHILD);
            foreach ($it as $file) {
                $name = $file->getFilename();
                if (str_ends_with($name, '.yaml') || str_ends_with($name, '.yml')) {
                    $out[] = substr(str_replace('\\', '/', $file->getPathname()), strlen($root) + 1);
                }
            }
        }
        sort($out, SORT_STRING);
        return $out;
    }

    /**
     * Adds the routes of one YAML route file: each entry with a `path` and
     * a `controller` of the form `X::method`, or an invokable `X`.
     */
    private function yaml(string $rel): void
    {
        $abs = $this->reg->p->root . '/' . $rel;
        $routes = Yaml::parse((string) $this->reg->p->read($abs));
        $file = new SourceFile($this->reg->p->relToRepo($abs), $rel, '', false);
        foreach ($routes as $entry) {
            $spec = Yaml::plain($entry['value']);
            if (!is_array($spec) || !is_string($spec['path'] ?? null) || !is_string($spec['controller'] ?? null)) {
                continue;
            }
            [$cls, $method] = str_contains($spec['controller'], '::') ? explode('::', $spec['controller'], 2) : [$spec['controller'], '__invoke'];
            $handler = $this->reg->r->method(ltrim($cls, '\\'), $method);
            if ($handler === null) {
                $this->reg->miss('YAML routes that name a controller method off the map stay out: %d.');
                continue;
            }
            $methods = $spec['methods'] ?? [];
            if (is_string($methods)) {
                $methods = explode('|', $methods);
            }
            $methods = array_map(fn ($m) => strtoupper(trim((string) $m)), is_array($methods) ? $methods : []);
            $this->add(Registry::join([$spec['path']]), $methods, $handler, $file, $entry['line']);
        }
    }
}
