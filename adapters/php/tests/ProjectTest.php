<?php

// Tests of the adapter on small invented projects that each test writes to
// a temporary folder: files that PHP refuses, overrides, and the forms of
// routes that the fixture does not hold.

declare(strict_types=1);

use Acu\Php\Extract;

/**
 * Maps a project of the given files with the laravel and symfony plugins.
 *
 * @param array<string, string> $files The PHP code of each file, without its opening tag, by path.
 * @return array<string, mixed>
 */
$map = function (array $files): array {
    $root = sys_get_temp_dir() . '/acu-php-' . bin2hex(random_bytes(8));
    mkdir($root);
    try {
        foreach ($files as $path => $code) {
            file_put_contents($root . '/' . $path, "<?php\n" . $code);
        }
        return Extract::run([
            'protocol' => 1,
            'root' => $root,
            'entryPoints' => [['plugin' => 'laravel'], ['plugin' => 'symfony']],
        ]);
    } finally {
        array_map('unlink', glob($root . '/*') ?: []);
        rmdir($root);
    }
};

/**
 * Returns the names of the routes that a statement registers for a
 * controller with all seven resource actions, sorted.
 *
 * @return list<string>
 */
$routes = function (string $statement) use ($map): array {
    $actions = '';
    foreach (['index', 'create', 'store', 'show', 'edit', 'update', 'destroy'] as $name) {
        $actions .= "    public function $name() {}\n";
    }
    $doc = $map([
        'C.php' => "class C {\n$actions}\n",
        'web.php' => "use Illuminate\\Support\\Facades\\Route;\n$statement\n",
    ]);
    $names = array_column($doc['entryPoints'] ?? [], 'name');
    sort($names, SORT_STRING);
    return $names;
};

/**
 * Returns the `overrides` edges of a PHP text, each as "from > to".
 *
 * @return list<string>
 */
$overrides = function (string $code) use ($map): array {
    $out = [];
    foreach ($map(['a.php' => $code])['edges'] as $e) {
        if ($e['kind'] === 'overrides') {
            $out[] = $e['from'] . ' > ' . $e['to'];
        }
    }
    return $out;
};

return [
    'a file whose use statements clash stays out with a note' => function () use ($map): void {
        $doc = $map([
            'a.php' => "use A\\Foo;\nuse B\\Foo;\nclass Clash {}\n",
            'b.php' => "use B\\Foo;\nclass Fine {}\n",
        ]);
        Assert::same(['php:#Fine'], array_column($doc['symbols'], 'id'), 'The other file stays on the map');
        $notes = implode("\n", $doc['meta']['adapters'][0]['notes']);
        Assert::true(str_contains($notes, 'a.php (line 3: Cannot use B\\Foo as Foo'), 'A note names the file, the line and the reason');
    },
    'a private method of a parent class counts as no override' => function () use ($overrides): void {
        Assert::same([], $overrides('class P { private function f() {} } class C extends P { public function f() {} }'), 'A private method of the parent');
        Assert::same([], $overrides('trait T { private function f() {} } class P { use T; } class C extends P { public function f() {} }'), 'A private method of a trait of the parent');
        Assert::same(['php:#C.f > php:#P.f'], $overrides('class P { protected function f() {} } class C extends P { public function f() {} }'), 'A protected method still counts');
        Assert::same(['php:#C.f > php:#I.f'], $overrides('interface I { function f(); } class P { private function f() {} } class C extends P implements I { public function f() {} }'), 'The interface behind the private method counts');
        Assert::same(['php:#C.f > php:#T.f'], $overrides('trait T { abstract private function f(); } class C { use T; private function f() {} }'), 'A private method of the class\'s own trait counts');
    },
    'laravel narrows a resource by each form of only and except' => function () use ($routes): void {
        $two = ['GET /b', 'GET /b/{b}'];
        Assert::same($two, $routes("Route::resource('b', C::class)->only(['index', 'show']);"), 'only() with an array');
        Assert::same($two, $routes("Route::resource('b', C::class)->only('index', 'show');"), 'only() with one argument each');
        Assert::same(['GET /b'], $routes("Route::resource('b', C::class)->only('index');"), 'only() with one string');
        Assert::same($two, $routes("Route::resource('b', C::class, ['only' => ['index', 'show']]);"), 'only in the options');
        Assert::same(['GET /b'], $routes("Route::resource('b', C::class, ['only' => 'index']);"), 'only in the options, as a string');
        Assert::same($two, $routes("Route::apiResource('b', C::class)->except('store', 'update', 'destroy');"), 'except() with one argument each');
        Assert::same($two, $routes("Route::apiResource('b', C::class, ['except' => ['store', 'update', 'destroy']]);"), 'except in the options');
        Assert::same(['GET /b/{b}'], $routes("Route::resource('b', C::class, ['only' => ['index']])->only('show');"), 'A later only() replaces the option');
    },
    'laravel names the parameter of a resource after the last slash' => function () use ($routes): void {
        Assert::same(['GET /admin/photos/{photo}'], $routes("Route::resource('admin/photos', C::class)->only('show');"), 'The prefix stays out of the parameter');
        Assert::same(['GET /a/b/photos/{photo}/comments/{comment}'], $routes("Route::resource('/a/b/photos.comments', C::class)->only('show');"), 'A nested resource keeps its prefix');
    },
    'symfony adds the HTTP methods of the class to each route' => function () use ($map): void {
        $doc = $map(['a.php' => "use Symfony\\Component\\Routing\\Attribute\\Route;\n#[Route('/api', methods: ['GET'])]\nclass C {\n    #[Route('/a')]\n    public function a() {}\n    #[Route('/b', methods: ['GET', 'POST'])]\n    public function b() {}\n}\n"]);
        Assert::same(['GET /api/a', 'GET /api/b', 'POST /api/b'], array_column($doc['entryPoints'], 'name'), 'Each method counts once');
    },
];
