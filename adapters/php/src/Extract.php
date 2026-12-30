<?php

// Builds the data format's document from an indexed project: containers,
// symbols, edges, tests and entry points, every list sorted, and the notes
// that state the limits of the run.

declare(strict_types=1);

namespace Acu\Php;

use Acu\Php\Plugins\Registry;
use PhpParser\Node;
use PhpParser\Node\Stmt;

/**
 * Turns a protocol-1 request into a document.
 */
final class Extract
{
    /** The adapter's program name, as `meta` reports it. */
    public const NAME = 'acu-adapter-php';

    /** The adapter's version. */
    public const VERSION = '0.1.0';

    /** @var list<string> The limits of every run, which the notes and the help text list. */
    public const LIMITS = [
        'Calls on values whose type the adapter cannot tell do not appear: an untyped parameter, a value from outside code, $x->$name(), new $class, variable functions and call_user_func.',
        'A call through an interface or an abstract method points at that method; the viewer follows implements and overrides edges.',
        '__call, __callStatic and __get hide what code runs; a call that only a @method tag explains counts as heuristic.',
        'Laravel facades and the container count only for a facade of the project whose accessor returns X::class (heuristic), and for app(X::class) and its kin.',
        'Code at file level, outside functions, makes no calls on the map, and a route closure at file level has no handler.',
        'Classes from vendor/ stay off the map; the adapter installs nothing, so their methods\' return types count as unknown.',
        'The resolver ignores the order of statements, and instanceof checks do not narrow a type.',
        'Blade templates stay out, an anonymous class makes no symbol, and a function declared inside if (!function_exists(...)) counts once.',
    ];

    /** @var array<string, array<string, mixed>> Edges, keyed by from, kind and to. */
    private array $edges = [];

    /** @var array<string, int> Call sites by category. */
    private array $stats = [Body::MAP => 0, Body::OUTSIDE => 0, Body::UNKNOWN => 0, 'heuristic' => 0];

    /** The resolver over the project's index. */
    private Resolver $r;

    /**
     * Prepares a run over one project.
     */
    private function __construct(
        /** The project that the run reads. */
        private Project $p,
        /** The symbols and units of the project. */
        private Index $index,
    ) {
        $this->r = new Resolver($index);
    }

    /**
     * Reads the project that a request names and returns its document.
     *
     * @param array<string, mixed> $request
     * @return array<string, mixed>
     */
    public static function run(array $request): array
    {
        $root = (string) ($request['root'] ?? '.');
        $repoRoot = (string) (($request['repoRoot'] ?? '') !== '' ? $request['repoRoot'] : $root);
        $options = is_array($request['options'] ?? null) ? $request['options'] : [];
        $project = new Project(
            self::absolute($repoRoot),
            self::absolute($root),
            array_values($request['include'] ?? []),
            array_values($request['exclude'] ?? []),
            array_values($request['tests'] ?? []),
            $options['phpVersion'] ?? null,
        );
        $wanted = [];
        foreach ($request['entryPoints'] ?? [] as $e) {
            $wanted[(string) ($e['plugin'] ?? '')] = is_array($e['options'] ?? null) ? $e['options'] : [];
        }
        Registry::check(array_keys($wanted));
        $x = new self($project, new Index($project));
        return $x->document($wanted);
    }

    /**
     * Returns an absolute path with forward slashes.
     */
    private static function absolute(string $path): string
    {
        $real = realpath($path);
        return str_replace('\\', '/', $real !== false ? $real : $path);
    }

    /**
     * Assembles the sorted document.
     *
     * @param array<string, array<string, mixed>> $wanted The plugins to run, with their options.
     * @return array<string, mixed>
     */
    private function document(array $wanted): array
    {
        $symbols = [];
        foreach ($this->index->syms as $s) {
            $symbols[] = $this->symbol($s);
        }
        usort($symbols, fn ($a, $b) => strcmp($a['id'], $b['id']));
        $this->relations();
        $external = [];
        $missing = [];
        $this->imports($external, $missing);
        $containers = $this->containers($external);
        $edges = array_values($this->edges);
        usort($edges, fn ($a, $b) => [$a['from'], $a['kind'], $a['line'] ?? 0, $a['to']] <=> [$b['from'], $b['kind'], $b['line'] ?? 0, $b['to']]);
        $tests = (new TestFinder($this->p, $this->index))->find();
        $plugins = new Registry($this->p, $this->r);
        $entryPoints = $plugins->run($wanted);
        $notes = self::LIMITS;
        $total = $this->stats[Body::MAP] + $this->stats[Body::OUTSIDE] + $this->stats[Body::UNKNOWN];
        $notes[] = sprintf(
            'Of %d call sites, %d resolved to code on the map (%d of them heuristic), %d to code outside the project or PHP itself, and %d sit on values of unknown type.',
            $total,
            $this->stats[Body::MAP],
            $this->stats['heuristic'],
            $this->stats[Body::OUTSIDE],
            $this->stats[Body::UNKNOWN],
        );
        $outside = [];
        foreach ($external as $names) {
            foreach ($names as $n => $_) {
                $outside[$n] = true;
            }
        }
        if ($outside !== []) {
            ksort($outside);
            $notes[] = sprintf('Units import %d outside namespaces (%s); the adapter installs nothing, so their types count as unknown.', count($outside), implode(', ', array_keys($outside)));
        }
        if ($missing !== []) {
            ksort($missing);
            $names = array_keys($missing);
            $notes[] = sprintf('%d imported names sit under the package\'s own namespaces but name nothing on the map: %s.', count($names), implode(', ', array_slice($names, 0, 5)) . (count($names) > 5 ? ', …' : ''));
        }
        foreach ($plugins->notes as $n) {
            $notes[] = $n;
        }
        if ($this->p->skipped !== []) {
            $skipped = $this->p->skipped;
            sort($skipped);
            $notes[] = 'These files stay out of the map, each for the reason in brackets: ' . implode('; ', $skipped) . '.';
        }
        $doc = [
            'version' => 1,
            'meta' => [
                'schemaVersion' => 1,
                'tool' => ['name' => self::NAME, 'version' => self::VERSION],
                'generated' => '',
                'languages' => ['php'],
                'adapters' => [[
                    'name' => 'php',
                    'version' => self::VERSION,
                    'language' => 'php',
                    'root' => $this->p->relToRepo($this->p->root),
                    'notes' => $notes,
                ]],
            ],
            'containers' => $containers,
            'symbols' => $symbols,
            'edges' => $edges,
        ];
        if ($entryPoints !== []) {
            $doc['entryPoints'] = $entryPoints;
        }
        if ($tests !== []) {
            $doc['tests'] = $tests;
        }
        return $doc;
    }

    /**
     * Returns the containers: the package, the units and the files.
     *
     * @param array<string, array<string, true>> $external Outside namespaces by unit.
     * @return list<array<string, mixed>>
     */
    private function containers(array $external): array
    {
        $pkg = 'php:pkg:' . $this->p->package;
        $out = [[
            'id' => $pkg,
            'kind' => 'package',
            'languageKind' => 'Composer package',
            'name' => $this->p->package,
            'path' => $this->p->relToRepo($this->p->root),
            'language' => 'php',
        ]];
        foreach ($this->index->units as $id => $u) {
            $dirs = array_map(fn (SourceFile $f) => dirname($f->path), $u['files']);
            $c = [
                'id' => $id,
                'kind' => $u['kind'],
                'languageKind' => $u['kind'] === 'namespace' ? 'namespace' : 'folder',
                'name' => $u['name'],
                'path' => self::common($dirs),
                'parent' => $pkg,
                'language' => 'php',
                'unit' => true,
            ];
            if (isset($external[$id])) {
                $names = array_keys($external[$id]);
                sort($names, SORT_STRING);
                $c['externalImports'] = $names;
            }
            $out[] = $c;
            foreach ($u['files'] as $f) {
                $fc = [
                    'id' => 'php:file:' . $f->path,
                    'kind' => 'file',
                    'languageKind' => 'file',
                    'name' => basename($f->path),
                    'path' => $f->path,
                    'parent' => $id,
                    'language' => 'php',
                ];
                if ($f->doc !== null) {
                    $doc = $this->docs($f->ctx ?? new NameCtx(''), null)->doc(new DocBlock($f->doc));
                    if ($doc !== null) {
                        $fc['doc'] = $doc;
                    }
                }
                $out[] = $fc;
            }
        }
        usort($out, fn ($a, $b) => strcmp($a['id'], $b['id']));
        return $out;
    }

    /**
     * Returns the deepest folder that holds all the given folders.
     *
     * @param list<string> $dirs
     */
    private static function common(array $dirs): string
    {
        if ($dirs === []) {
            return '.';
        }
        $parts = explode('/', $dirs[0]);
        foreach ($dirs as $d) {
            $other = explode('/', $d);
            $i = 0;
            while ($i < count($parts) && $i < count($other) && $parts[$i] === $other[$i]) {
                $i++;
            }
            $parts = array_slice($parts, 0, $i);
        }
        return $parts === [] ? '.' : implode('/', $parts);
    }

    /**
     * Returns a doc writer whose links resolve in a scope.
     */
    private function docs(NameCtx $ctx, ?Sym $cls): DocFormat
    {
        return new DocFormat(fn (string $t) => $this->target($t, $ctx, $cls));
    }

    /**
     * Resolves a doc link target such as `Library`, `Library::borrow()`,
     * `Book::$title` or `lending_boot()` to a symbol ID.
     */
    public function target(string $target, NameCtx $ctx, ?Sym $cls): ?string
    {
        $t = trim($target);
        $call = str_ends_with($t, '()');
        if ($call) {
            $t = substr($t, 0, -2);
        }
        if ($t === '') {
            return null;
        }
        if (str_contains($t, '::')) {
            [$c, $member] = explode('::', $t, 2);
            $lower = strtolower($c);
            $fqn = in_array($lower, ['self', 'static', '$this'], true) ? $cls?->fqn : ($lower === 'parent' ? $cls?->extends : $ctx->resolveClass($c));
            if ($fqn === null) {
                return null;
            }
            if ($member !== '' && $member[0] === '$') {
                return $this->r->property($fqn, substr($member, 1))?->id;
            }
            $m = $call ? null : $this->r->constant($fqn, $member);
            return ($m ?? $this->r->method($fqn, $member))?->id;
        }
        if ($t[0] === '$') {
            return $cls !== null ? $this->r->property($cls->fqn, substr($t, 1))?->id : null;
        }
        if (!$call) {
            $c = $this->r->cls($ctx->resolveClass($t));
            if ($c !== null) {
                return $c->id;
            }
        }
        foreach ($ctx->functionCandidates($t) as $name) {
            $fn = $this->index->functions[strtolower($name)] ?? null;
            if ($fn !== null) {
                return $fn->id;
            }
        }
        if ($call && $cls !== null) {
            return $this->r->method($cls->fqn, $t)?->id;
        }
        return null;
    }

    /**
     * Writes one symbol in the data format.
     *
     * @return array<string, mixed>
     */
    private function symbol(Sym $s): array
    {
        $out = [
            'id' => $s->id,
            'kind' => $s->kind,
            'languageKind' => $s->languageKind,
            'name' => $s->kind === 'property' ? '$' . $s->name : $s->name,
            'parent' => $s->parent,
            'language' => 'php',
            'exported' => $s->exported,
            'location' => ['path' => $s->file->path, 'line' => $s->line, 'endLine' => max($s->line, $s->endLine)],
        ];
        $cls = $s->isClassLike() ? $s : $s->owner;
        if ($s->doc !== null) {
            $doc = $this->docs($s->ctx, $cls)->doc($s->doc);
            if ($doc !== null) {
                $out['doc'] = $doc;
            }
        }
        if ($s->templates !== []) {
            $names = [];
            foreach ($s->doc?->tags ?? [] as $tag) {
                if (str_starts_with(strtolower($tag['name']), 'template')) {
                    $names[] = trim((string) (preg_split('/\s+/', trim($tag['body']))[0] ?? ''));
                }
            }
            $out['typeParams'] = '<' . implode(', ', array_filter($names)) . '>';
        }
        if ($s->isCallable()) {
            $params = [];
            foreach ($s->params as $p) {
                $param = ['name' => $p->name, 'type' => $p->text()];
                $refs = $this->refs([$p->type, $p->docType]);
                if ($refs !== []) {
                    $param['refs'] = $refs;
                }
                if ($p->default !== null || $p->rest) {
                    $param['optional'] = true;
                }
                if ($p->rest) {
                    $param['rest'] = true;
                }
                if ($p->default !== null) {
                    $param['default'] = $p->default;
                }
                $params[] = $param;
            }
            $results = [];
            $ret = $s->returnType ?? $s->docReturn;
            if ($ret !== null) {
                $result = ['type' => $ret->text];
                $refs = $this->refs([$s->returnType, $s->docReturn]);
                if ($refs !== []) {
                    $result['refs'] = $refs;
                }
                $results[] = $result;
            }
            $out['signature'] = ['params' => $params, 'results' => $results];
            if ($s->signature !== null && $s->signature !== '') {
                $out['signature']['text'] = $s->signature;
            }
        }
        $type = $s->type ?? $s->docType;
        if ($type !== null && $type->text !== '') {
            $t = ['text' => $type->text];
            $refs = $this->refs([$s->type, $s->docType]);
            if ($refs !== []) {
                $t['refs'] = $refs;
            }
            $out['type'] = $t;
        }
        if ($s->value !== null) {
            $out['value'] = $s->value;
        }
        if ($s->modifiers !== []) {
            $mods = array_values(array_unique($s->modifiers));
            sort($mods, SORT_STRING);
            $out['modifiers'] = $mods;
        }
        if ($s->annotations !== []) {
            $out['annotations'] = $s->annotations;
        }
        if ($s->isClassLike()) {
            $outside = [];
            foreach ([$s->extends, ...$s->interfaces, ...$s->traits] as $name) {
                if ($name !== null && $this->r->cls($name) === null) {
                    $outside[ltrim($name, '\\')] = true;
                }
            }
            if ($outside !== []) {
                $names = array_keys($outside);
                sort($names, SORT_STRING);
                $out['satisfies'] = $names;
            }
        }
        return $out;
    }

    /**
     * Returns the sorted IDs of the project's class-likes that some types name.
     *
     * @param list<?Type> $types
     * @return list<string>
     */
    private function refs(array $types): array
    {
        $ids = [];
        foreach ($types as $t) {
            foreach ($t?->names ?? [] as $n) {
                $c = $this->r->cls($n);
                if ($c !== null) {
                    $ids[$c->id] = true;
                }
            }
        }
        $ids = array_keys($ids);
        sort($ids, SORT_STRING);
        return $ids;
    }

    /**
     * Adds one edge, or counts one more use of an edge already added.
     */
    private function edge(string $from, string $to, string $kind, string $confidence, ?int $line): void
    {
        $key = $from . "\0" . $kind . "\0" . $to;
        if (!isset($this->edges[$key])) {
            $e = ['from' => $from, 'to' => $to, 'kind' => $kind, 'confidence' => $confidence];
            if ($line !== null) {
                $e['line'] = $line;
            }
            $this->edges[$key] = $e;
            return;
        }
        $e = &$this->edges[$key];
        $e['count'] = ($e['count'] ?? 1) + 1;
        if ($confidence === 'exact') {
            $e['confidence'] = 'exact';
        }
        if ($line !== null && (!isset($e['line']) || $line < $e['line'])) {
            $e['line'] = $line;
        }
        // Keep the schema's field order: count comes last.
        $count = $e['count'];
        unset($e['count']);
        $e['count'] = $count;
    }

    /**
     * Adds the calls, the type edges, and the edges between class-likes.
     */
    private function relations(): void
    {
        foreach ($this->index->syms as $s) {
            if ($s->isClassLike()) {
                $this->hierarchy($s);
            } elseif ($s->isCallable()) {
                $this->typeEdges($s);
                if (!$s->magic) {
                    $this->calls($s);
                }
                $over = $this->r->overridden($s);
                if ($over !== null && !$s->magic) {
                    $this->edge($s->id, $over->id, 'overrides', 'exact', $s->line);
                }
            } elseif ($s->kind === 'property') {
                foreach ($this->refs([$s->type, $s->docType]) as $id) {
                    $this->edge($s->id, $id, 'field_type', 'exact', $s->line);
                }
            }
        }
    }

    /**
     * Adds the `extends` and `implements` edges of a class-like.
     */
    private function hierarchy(Sym $s): void
    {
        $parents = $s->kind === 'interface' ? $s->interfaces : array_filter([$s->extends]);
        foreach ($parents as $name) {
            $c = $this->r->cls($name);
            if ($c !== null) {
                $this->edge($s->id, $c->id, 'extends', 'exact', $s->line);
            }
        }
        foreach ($s->traits as $name) {
            $c = $this->r->cls($name);
            if ($c !== null) {
                $this->edge($s->id, $c->id, 'extends', 'exact', $s->line);
            }
        }
        if ($s->kind !== 'interface') {
            foreach ($s->interfaces as $name) {
                $c = $this->r->cls($name);
                if ($c !== null) {
                    $this->edge($s->id, $c->id, 'implements', 'exact', $s->line);
                }
            }
        }
    }

    /**
     * Adds the `param_type` and `return_type` edges of a callable.
     */
    private function typeEdges(Sym $s): void
    {
        foreach ($s->params as $p) {
            foreach ($this->refs([$p->type, $p->docType]) as $id) {
                $this->edge($s->id, $id, 'param_type', 'exact', $s->line);
            }
        }
        foreach ($this->refs([$s->returnType, $s->docReturn]) as $id) {
            $this->edge($s->id, $id, 'return_type', 'exact', $s->line);
        }
    }

    /**
     * Adds the `calls` edges of a callable's body, and counts its call sites.
     */
    private function calls(Sym $s): void
    {
        $node = $s->node;
        if (!$node instanceof Stmt\ClassMethod && !$node instanceof Stmt\Function_) {
            return;
        }
        if ($node->stmts === null) {
            return;
        }
        $body = new Body($this->r, $node->stmts, $s->params, $s->owner, $s->file, $this->index->types($s));
        foreach ($body->calls() as $c) {
            $this->stats[$c['category']]++;
            if ($c['target'] === null) {
                continue;
            }
            if ($c['confidence'] === 'heuristic') {
                $this->stats['heuristic']++;
            }
            $this->edge($s->id, $c['target']->id, 'calls', $c['confidence'], $c['line']);
        }
    }

    /**
     * Adds the `imports` edges between units, and collects the outside
     * namespaces that each unit imports and the names that resolve to nothing.
     *
     * @param array<string, array<string, true>> $external
     * @param array<string, true> $missing
     */
    private function imports(array &$external, array &$missing): void
    {
        foreach ($this->index->files as $f) {
            foreach ($f->uses as [$kind, $name, $line]) {
                $target = match ($kind) {
                    'function' => $this->index->functions[strtolower($name)] ?? null,
                    'const' => $this->index->constants[$name] ?? null,
                    default => $this->r->cls($name),
                };
                $unit = $target?->unit();
                if ($unit === null && $kind === 'class' && isset($this->index->units['php:ns:' . $name])) {
                    $unit = 'php:ns:' . $name;
                }
                if ($unit !== null) {
                    if ($unit !== $f->unit) {
                        $this->edge($f->unit, $unit, 'imports', 'exact', null);
                    }
                    continue;
                }
                // A name without a namespace belongs to PHP itself or to a
                // library's global helpers; it names no package, so it
                // stays out of externalImports.
                if (!str_contains($name, '\\') || self::builtin($name)) {
                    continue;
                }
                if ($this->p->owns($name)) {
                    $missing[$name] = true;
                    continue;
                }
                $first = explode('\\', $name)[0];
                $external[$f->unit][$first] = true;
            }
        }
    }

    /**
     * Reports whether PHP itself, as the adapter runs it, defines a class,
     * interface or enum of that name. It never autoloads.
     */
    private static function builtin(string $name): bool
    {
        if (class_exists($name, false) || interface_exists($name, false) || (function_exists('enum_exists') && enum_exists($name, false))) {
            return (new \ReflectionClass($name))->isInternal();
        }
        if (function_exists($name)) {
            return (new \ReflectionFunction($name))->isInternal();
        }
        return false;
    }
}
