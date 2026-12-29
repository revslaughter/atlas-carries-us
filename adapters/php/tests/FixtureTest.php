<?php

// Tests of the adapter on the invented fixture in testdata/fixture: the
// golden file, the schema, and named facts that read as sentences.
//
// Rewrite the golden file after a deliberate change with
// `UPDATE_GOLDEN=1 php adapters/php/tests/run.php`, then read the diff.

declare(strict_types=1);

use Acu\Php\Extract;
use Acu\Php\Json;

$adapter = dirname(__DIR__);
$fixture = $adapter . '/testdata/fixture';
$golden = $adapter . '/testdata/golden/fixture.json';
$schema = dirname($adapter, 2) . '/schema/atlas.schema.json';

/**
 * Maps the fixture with every plugin, as acu asks.
 *
 * @return array<string, mixed>
 */
$run = function () use ($fixture): array {
    return Extract::run([
        'protocol' => 1,
        'repoRoot' => $fixture,
        'root' => $fixture,
        'include' => [],
        'exclude' => [],
        'tests' => [],
        'options' => [],
        'entryPoints' => [['plugin' => 'laravel'], ['plugin' => 'symfony'], ['plugin' => 'wordpress']],
    ]);
};

$doc = $run();

/**
 * Reports whether the document holds an edge.
 */
$edge = function (string $from, string $kind, string $to, string $confidence = 'exact') use ($doc): void {
    foreach ($doc['edges'] as $e) {
        if ($e['from'] === $from && $e['kind'] === $kind && $e['to'] === $to) {
            Assert::same($confidence, $e['confidence'], "The edge $from $kind $to counts as $confidence");
            return;
        }
    }
    throw new RuntimeException("$from does not $kind $to");
};

/**
 * Returns the entry point with an ID, or null.
 *
 * @return array<string, mixed>|null
 */
$entry = function (string $id) use ($doc): ?array {
    foreach ($doc['entryPoints'] as $e) {
        if ($e['id'] === $id) {
            return $e;
        }
    }
    return null;
};

/**
 * Returns the symbol with an ID, or fails.
 *
 * @return array<string, mixed>
 */
$symbol = function (string $id) use ($doc): array {
    foreach ($doc['symbols'] as $s) {
        if ($s['id'] === $id) {
            return $s;
        }
    }
    throw new RuntimeException("The map holds no symbol $id");
};

return [
    'the output matches the golden file' => function () use ($doc, $golden) {
        $got = Json::encode($doc);
        if (getenv('UPDATE_GOLDEN') !== false && getenv('UPDATE_GOLDEN') !== '') {
            file_put_contents($golden, $got);
        }
        Assert::true($got === file_get_contents($golden), 'The output differs from testdata/golden/fixture.json; run with UPDATE_GOLDEN=1 after a deliberate change, then read the diff');
    },
    'two runs give the same bytes' => function () use ($doc, $run) {
        Assert::true(Json::encode($doc) === Json::encode($run()), 'A second run writes the same document');
    },
    'the output follows the schema' => function () use ($doc, $schema) {
        $value = json_decode(Json::encode($doc));
        $value->meta->generated = '2000-01-01T00:00:00Z';
        $root = json_decode((string) file_get_contents($schema));
        Assert::same([], SchemaCheck::validate($value, $root, $root), 'The document follows schema/atlas.schema.json');
    },
    'every ID is unique' => function () use ($doc) {
        $ids = array_merge(array_column($doc['containers'], 'id'), array_column($doc['symbols'], 'id'), array_column($doc['entryPoints'], 'id'));
        Assert::same(count($ids), count(array_unique($ids)), 'No two containers, symbols or entry points share an ID');
    },
    'a namespace makes a unit, and a folder of global files makes one too' => function () use ($doc) {
        $units = [];
        foreach ($doc['containers'] as $c) {
            if ($c['unit'] ?? false) {
                $units[$c['id']] = $c['path'];
            }
        }
        Assert::same('src/Store', $units['php:ns:Lending\\Store'] ?? null, 'The namespace Lending\\Store is a unit at src/Store');
        Assert::same('routes', $units['php:dir:routes'] ?? null, 'The global files in routes/ make a unit');
    },
    'a call through an interface points at the interface method' => function () use ($edge) {
        $edge('php:Lending#Library.borrow', 'calls', 'php:Lending\\Store#Store.find');
    },
    'a property without a type takes the class that the constructor assigns' => function () use ($edge) {
        $edge('php:Lending#Library.borrow', 'calls', 'php:Lending#Ledger.record');
    },
    'a call in a namespace falls back to a global function' => function () use ($edge) {
        $edge('php:Lending#Library.member', 'calls', 'php:#lending_slug');
    },
    'a call that only a @method tag explains counts as heuristic' => function () use ($edge) {
        $edge('php:Lending#Library.member', 'calls', 'php:Lending\\Domain#Member.findByEmail', 'heuristic');
    },
    'a static call on a facade of the project reaches the class behind it' => function () use ($edge) {
        $edge('php:Lending\\Http\\Controllers#BookController.show', 'calls', 'php:Lending\\Store#MemoryStore.find', 'heuristic');
    },
    'a call through $this reaches a method of a trait that a trait uses' => function () use ($edge) {
        $edge('php:Lending\\Store#MemoryStore.save', 'calls', 'php:Lending\\Store#CountsWrites.remember');
    },
    'parent::__construct reaches the parent constructor' => function () use ($edge) {
        $edge('php:Lending\\Store#MemoryStore.__construct', 'calls', 'php:Lending\\Store#AbstractStore.__construct');
    },
    'extends, trait use and implements point at the thing used' => function () use ($edge) {
        $edge('php:Lending\\Store#MemoryStore', 'extends', 'php:Lending\\Store#AbstractStore');
        $edge('php:Lending\\Store#AbstractStore', 'extends', 'php:Lending\\Store#Paged');
        $edge('php:Lending\\Store#AbstractStore', 'implements', 'php:Lending\\Store#Store');
        $edge('php:Lending\\Domain#Status', 'implements', 'php:Lending\\Domain#Labelled');
    },
    'a method overrides the nearest method of the same name' => function () use ($edge) {
        $edge('php:Lending\\Store#MemoryStore.find', 'overrides', 'php:Lending\\Store#AbstractStore.find');
        $edge('php:Lending\\Store#MemoryStore.all', 'overrides', 'php:Lending\\Store#Store.all');
    },
    'type edges come from declared types and PHPDoc' => function () use ($edge) {
        $edge('php:Lending#Library.borrow', 'param_type', 'php:Lending\\Domain#BookId');
        $edge('php:Lending#Library.borrow', 'return_type', 'php:Lending\\Domain#Loan');
        $edge('php:Lending\\Store#Paged.page', 'return_type', 'php:Lending\\Domain#Book');
        $edge('php:Lending\\Domain#Book.$status', 'field_type', 'php:Lending\\Domain#Status');
    },
    'a use statement makes an import between units' => function () use ($edge) {
        $edge('php:dir:routes', 'imports', 'php:ns:Lending\\Http\\Controllers');
    },
    'a promoted parameter keeps its own comment' => function () use ($symbol, $edge) {
        Assert::same('The book that the member holds.', $symbol('php:Lending\\Domain#Loan.$book')['doc']['summary'] ?? null, 'The comment documents the property');
        $edge('php:Lending#Ledger.$loans', 'field_type', 'php:Lending\\Domain#Loan');
    },
    'a promoted parameter with only private(set) makes a property' => function () use ($symbol) {
        $p = $symbol('php:Lending\\Domain#Loan.$note');
        Assert::same(['promoted property', ['public']], [$p['languageKind'], $p['modifiers']], 'The property reads as public');
    },
    'tags declare magic members' => function () use ($symbol) {
        $p = $symbol('php:Lending\\Domain#Member.$name');
        Assert::same('magic property', $p['languageKind'], '@property makes a magic property');
        Assert::true(in_array('magic', $p['modifiers'], true), 'A magic property carries the modifier magic');
    },
    'outside parents go to satisfies' => function () use ($symbol) {
        Assert::same(['Illuminate\\Database\\Eloquent\\Model'], $symbol('php:Lending\\Domain#Member')['satisfies'] ?? null, 'Member satisfies the Eloquent model');
    },
    'laravel finds routes, groups, resources and commands' => function () use ($entry) {
        Assert::same('php:Lending\\Http\\Controllers#LoanController.__invoke', $entry('http:POST /books/{id}/loans')['handler'] ?? null, 'An invokable controller serves its route');
        Assert::same('php:Lending\\Http\\Controllers#MemberController.show', $entry('http:GET /members/{member}')['handler'] ?? null, 'A controller group names the method as a string');
        Assert::same('php:Lending\\Http\\Controllers#BookController.search', $entry('http:POST /search')['handler'] ?? null, 'Route::match and "X@m" name the method');
        Assert::same('php:Lending\\Http\\Controllers#BookController.index', $entry('http:GET /api/books')['handler'] ?? null, 'routes/api.php serves under /api');
        Assert::same(null, $entry('http:DELETE /api/books/{book}'), 'except() leaves destroy out');
        Assert::same('php:Lending\\Http\\Controllers#BookController.destroy', $entry('http:DELETE /admin/books/{book}')['handler'] ?? null, 'A prefix group adds its prefix');
        Assert::same('php:Lending\\Console#OverdueCommand.handle', $entry('cli:artisan lending:overdue')['handler'] ?? null, 'A $signature makes an artisan command');
    },
    'symfony finds attribute routes, YAML routes and commands' => function () use ($entry) {
        Assert::same('php:Lending\\Symfony#ReportController.overdue', $entry('http:GET /reports/overdue')['handler'] ?? null, 'A class #[Route] gives a prefix');
        Assert::same('php:Lending\\Symfony#ReportController.shelf', $entry('http:HEAD /reports/shelf')['handler'] ?? null, 'methods: lists each HTTP method');
        Assert::same('php:Lending\\Symfony#HealthController.__invoke', $entry('http:GET /health')['handler'] ?? null, 'A #[Route] on an invokable class routes to __invoke');
        Assert::same('php:Lending\\Symfony#ReportController.catalog', $entry('http:GET /catalog')['handler'] ?? null, 'config/routes.yaml names a controller method');
        Assert::same('php:Lending\\Symfony#ExportCommand.execute', $entry('cli:lending:export')['handler'] ?? null, '#[AsCommand] makes a command');
    },
    'wordpress finds actions and filters' => function () use ($entry) {
        Assert::same('php:#lending_init', $entry('message:action init')['handler'] ?? null, 'A function name serves an action');
        Assert::same('php:Lending\\WordPress#Hooks.append', $entry('message:filter the_content')['handler'] ?? null, '[X::class, "m"] serves a filter');
        Assert::same('php:Lending\\WordPress#Hooks.footer', $entry('message:action wp_footer')['handler'] ?? null, '[$this, "m"] serves an action');
        Assert::same(true, $entry('message:filter the_title')['inline'] ?? null, 'A closure in a method serves inline');
        foreach (['the_excerpt', 'comment_text', 'widget_text'] as $hook) {
            Assert::same('php:Lending\\WordPress#Hooks.append', $entry('message:filter ' . $hook)['handler'] ?? null, "A callback of $hook names its own class");
        }
    },
    'tests from PHPUnit and Pest record the symbols they use' => function () use ($doc) {
        $names = array_column($doc['tests']['php:Lending\\Store#MemoryStore.find'] ?? [], 'name');
        Assert::same(['Lending\\Tests\\Unit\\LibraryTest::store_finds_a_book'], $names, 'A #[Test] method records MemoryStore.find');
        $names = array_column($doc['tests']['php:Lending#Library.overdue'] ?? [], 'name');
        Assert::same(['tests/Feature/RoutesTest.php::loans › it counts no overdue loans at first'], $names, 'A Pest test inside describe joins the names');
        $names = array_column($doc['tests']['php:Lending#Library.member'] ?? [], 'name');
        Assert::same(['Lending\\Tests\\Unit\\LibraryTest::test_knows_no_member'], $names, 'A call through a property of the test class counts');
        $names = array_column($doc['tests']['php:Lending\\Store#AbstractStore.count'] ?? [], 'name');
        Assert::true(in_array('Lending\\Tests\\Unit\\LibraryTest::test_empty_store', $names, true), 'So does a call on what a helper of the test class returns');
    },
    'a file that does not parse stays out with a note' => function () use ($doc) {
        $notes = implode("\n", $doc['meta']['adapters'][0]['notes']);
        Assert::true(str_contains($notes, 'src/Broken.php (line 10'), 'A note names src/Broken.php');
    },
];
