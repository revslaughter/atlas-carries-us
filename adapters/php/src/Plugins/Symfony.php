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
     * Returns the path and the HTTP methods of a Route attribute.
     *
     * @param array<Node\Arg> $args
     * @return array{0: ?string, 1: list<string>}
     */
    private static function route(array $args): array
    {
        $path = Registry::string(Registry::arg($args, 0, 'path'));
        $methods = Registry::strings(Registry::arg($args, 6, 'methods')) ?? [];
        return [$path, array_map('strtoupper', $methods)];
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
        $classRoutes = self::attributes($cls->node, self::ROUTE);
        if ($classRoutes !== []) {
            [$prefix, $shared] = self::route($classRoutes[0]['args']);
            $prefix ??= '';
        }
        $found = false;
        foreach ($cls->methods as $m) {
            if ($m->magic || $m->node === null) {
                continue;
            }
            foreach (self::attributes($m->node, self::ROUTE) as $attr) {
                [$path, $methods] = self::route($attr['args']);
                if ($path === null) {
                    continue;
                }
                $found = true;
                $this->add(Registry::join([$prefix, $path]), [...$shared, ...$methods], $m, $cls->file, $attr['line']);
            }
        }
        if (!$found && $classRoutes !== []) {
            $invoke = $cls->methods['__invoke'] ?? null;
            if ($invoke !== null) {
                [$path, $methods] = self::route($classRoutes[0]['args']);
                $this->add(Registry::join([$path ?? '']), $methods, $invoke, $cls->file, $classRoutes[0]['line']);
            }
        }
    }

    /**
     * Adds one route per HTTP method, each once; a route without methods answers any.
     *
     * @param list<string> $methods
     */
    private function add(string $path, array $methods, Sym $handler, SourceFile $f, int $line): void
    {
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
        if (is_dir($dir)) {
            $it = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS));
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
        $routes = Yaml::parse((string) file_get_contents($abs));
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
