<?php

// Tests of the entry-point plugins on forms that the fixture does not hold:
// Laravel's group namespaces, resource options and route files, Symfony's
// method constants, and WordPress callbacks that name their own class.

declare(strict_types=1);

$use = "use Illuminate\\Support\\Facades\\Route;\n";

$controllers = [
    'app/Http/Controllers/HomeController.php' => 'namespace App\Http\Controllers; class HomeController { public function index() {} }',
    'app/Http/Controllers/Admin/HomeController.php' => 'namespace App\Http\Controllers\Admin; class HomeController { public function index() {} }',
];

/**
 * Returns the names of the entry points of a project, sorted.
 *
 * @param array<string, string> $files
 * @return list<string>
 */
$names = fn (array $files): array => array_keys(TempProject::handlers(TempProject::map($files)));

/**
 * Returns the names of the routes that a statement registers for a
 * controller with the actions index, show and edit, sorted.
 *
 * @return list<string>
 */
$resource = fn (string $statement): array => $names([
    'C.php' => 'class C { public function index() {} public function show() {} public function edit() {} }',
    'web.php' => $use . $statement,
]);

return [
    'laravel puts the namespace of a group before the class' => function () use ($use, $controllers): void {
        $handlers = TempProject::handlers(TempProject::map($controllers + ['routes/web.php' => $use
            . "Route::get('/', 'HomeController@index');\n"
            . "Route::namespace('Admin')->prefix('a')->group(function () { Route::get('/', 'HomeController@index'); });\n"
            . "Route::group(['namespace' => 'Admin', 'prefix' => 'b'], function () { Route::get('/', 'HomeController@index'); });\n"
            . "Route::namespace('App\\Http')->group(function () { Route::namespace('Controllers\\Admin')->prefix('c')->group(function () { Route::get('/', 'HomeController@index'); }); });\n"
            . "Route::namespace('Admin')->prefix('d')->group(function () { Route::controller('HomeController')->group(function () { Route::get('/', 'index'); }); });\n"
            . "Route::namespace('Admin')->prefix('e')->group(function () { Route::namespace('\\App\\Http\\Controllers')->group(function () { Route::get('/', 'HomeController@index'); }); });\n"]));
        $home = 'php:App\Http\Controllers#HomeController.index';
        $admin = 'php:App\Http\Controllers\Admin#HomeController.index';
        Assert::same(['GET /' => $home, 'GET /a' => $admin, 'GET /b' => $admin, 'GET /c' => $admin, 'GET /d' => $admin, 'GET /e' => $home], $handlers, 'Each group gives its namespace');
    },
    'laravel names no handler under a namespace that it cannot read' => function () use ($use, $controllers): void {
        $doc = TempProject::map($controllers + ['routes/web.php' => $use . "Route::namespace(\$x)->group(function () { Route::get('/', 'HomeController@index'); });"]);
        Assert::same([], TempProject::handlers($doc), 'The route stays out');
        Assert::true(str_contains(TempProject::notes($doc), 'Routes whose action the laravel plugin cannot read, such as a variable, stay out: 1.'), 'A note counts it');
    },
    'laravel reads the shallow option of a resource' => function () use ($resource): void {
        $want = ['GET /comments/{comment}', 'GET /comments/{comment}/edit', 'GET /photos/{photo}/comments'];
        Assert::same($want, $resource("Route::resource('photos.comments', C::class)->shallow();"), 'shallow()');
        Assert::same($want, $resource("Route::resource('photos.comments', C::class, ['shallow' => true]);"), 'shallow in the options');
        Assert::same(['GET /x/a/comments/{comment}'], $resource("Route::prefix('x')->group(fn () => Route::resource('a/photos.comments', C::class)->shallow()->only('show'));"), 'The prefixes stay');
        Assert::same(['GET /photos/{photo}/comments/{comment}'], $resource("Route::resource('photos.comments', C::class)->shallow(false)->only('show');"), 'shallow(false)');
    },
    'laravel reads the parameter names of a resource' => function () use ($resource): void {
        $want = ['GET /users/{admin_user}'];
        Assert::same($want, $resource("Route::resource('users', C::class)->parameters(['users' => 'admin_user'])->only('show');"), 'parameters()');
        Assert::same($want, $resource("Route::resource('users', C::class)->parameter('users', 'admin-user')->only('show');"), 'parameter()');
        Assert::same($want, $resource("Route::resource('users', C::class, ['parameters' => ['users' => 'admin_user'], 'only' => 'show']);"), 'parameters in the options');
        Assert::same(['GET /users/{u}/posts/{post}'], $resource("Route::resource('users.posts', C::class)->parameters(['users' => 'u'])->only('show');"), 'The name of a parent');
    },
    'laravel leaves out a resource with an option that it cannot read' => function () use ($use): void {
        foreach (['->parameters($x)', '->parameters($x)->parameter("b", "c")', '->only($x)', '->shallow($x)'] as $call) {
            $doc = TempProject::map(['web.php' => $use . "class C { public function show() {} }\nRoute::resource('b', C::class)$call;"]);
            Assert::same([], TempProject::handlers($doc), "The routes with $call");
            Assert::true(str_contains(TempProject::notes($doc), 'Laravel resource routes with an option that the laravel plugin cannot read'), "A note counts $call");
        }
    },
    'laravel reads a route file under the group that loads it' => function () use ($use, $names, $controllers): void {
        $home = '[\App\Http\Controllers\HomeController::class, "index"]';
        $admin = $use . "Route::get('/home', $home);";
        foreach (["base_path('routes/admin.php')", "__DIR__ . '/admin.php'", "'routes/admin.php'", "base_path() . '/routes/admin.php'", "dirname(__DIR__) . '/routes/../routes/admin.php'", "[base_path('routes/admin.php')]", "function () { require __DIR__ . '/admin.php'; }"] as $path) {
            Assert::same(['GET /admin/home'], $names($controllers + ['routes/web.php' => $use . "Route::prefix('admin')->group($path);", 'routes/admin.php' => $admin]), "The path $path");
        }
        Assert::same(['GET /admin/home'], $names($controllers + ['routes/web.php' => $use . "Route::group(['prefix' => 'admin'], base_path('routes/admin.php'));", 'routes/admin.php' => $admin]), 'Route::group with attributes');
        Assert::same(['GET /a/home', 'GET /b/home'], $names($controllers + ['routes/web.php' => $use . "Route::prefix('a')->group(__DIR__ . '/admin.php');\nRoute::prefix('b')->group(__DIR__ . '/admin.php');", 'routes/admin.php' => $admin]), 'Two groups load one file');
        Assert::same(['GET /a/b/home'], $names($controllers + ['routes/web.php' => $use . "Route::prefix('a')->group(__DIR__ . '/x.php');", 'routes/x.php' => $use . "Route::prefix('b')->group(__DIR__ . '/admin.php');", 'routes/admin.php' => $admin]), 'A loaded file loads another');
        Assert::same(['GET /home'], $names($controllers + ['routes/web.php' => $admin . "\nRoute::prefix('a')->group(__DIR__ . '/web.php');"]), 'A file that loads itself counts once');
    },
    'laravel reads the groups of a route service provider and of bootstrap/app.php' => function () use ($use, $controllers): void {
        $files = $controllers + [
            'routes/api.php' => $use . "Route::get('/home', 'HomeController@index');",
            'routes/web.php' => $use . "Route::get('/', 'HomeController@index');",
        ];
        $handlers = TempProject::handlers(TempProject::map($files + ['app/Providers/RouteServiceProvider.php' => "namespace App\\Providers;\n$use"
            . "class RouteServiceProvider extends \\Illuminate\\Foundation\\Support\\Providers\\RouteServiceProvider {\nprotected \$namespace = 'App\\Http\\Controllers\\Admin';\n"
            . "public function boot() { \$this->routes(function () {\nRoute::prefix('api')->middleware('api')->namespace(\$this->namespace)->group(base_path('routes/api.php'));\n"
            . "Route::middleware('web')->group(base_path('routes/web.php'));\n}); }\n}"]));
        Assert::same(['GET /' => 'php:App\Http\Controllers#HomeController.index', 'GET /api/home' => 'php:App\Http\Controllers\Admin#HomeController.index'], $handlers, 'The provider gives the prefix once, and the namespace');
        $handlers = TempProject::handlers(TempProject::map($files + ['bootstrap/app.php' => "use Illuminate\\Foundation\\Application;\n$use"
            . "return Application::configure(basePath: dirname(__DIR__))->withRouting(web: __DIR__ . '/../routes/web.php', then: function () { Route::prefix('v2')->group(base_path('routes/api.php')); })->create();"]));
        Assert::same(['GET /', 'GET /v2/home'], array_keys($handlers), 'The closure of withRouting loads a file');
    },
    'laravel counts a group whose file it cannot find' => function () use ($use): void {
        foreach (['$file', "base_path('routes/none.php')", "storage_path('x.php')"] as $path) {
            $notes = TempProject::notes(TempProject::map(['web.php' => $use . "Route::prefix('admin')->group($path);"]));
            Assert::true(str_contains($notes, 'Laravel route groups load a file that sits off the map') && str_contains($notes, 'lacks what the group adds: 1.'), "A note counts $path");
        }
    },
    'laravel and symfony read the method constants of Request' => function () use ($use): void {
        $doc = TempProject::map([
            'C.php' => "use Symfony\\Component\\HttpFoundation\\Request;\nuse Symfony\\Component\\Routing\\Attribute\\Route;\nclass C {\n"
                . "#[Route('/new', methods: [Request::METHOD_POST])]\npublic function create() {}\n#[Route('/both', methods: [Request::METHOD_GET, 'POST'])]\npublic function both() {}\n"
                . "#[Route('/some', methods: ['GET', self::OTHER])]\npublic function some() {}\n#[Route('/none', methods: self::OTHER)]\npublic function none() {}\n#[Route('/any')]\npublic function any() {}\n}",
            'web.php' => "use Illuminate\\Http\\Request;\n$use" . "Route::match([Request::METHOD_PUT, 'patch'], '/m', [C::class, 'any']);\nRoute::match(\$x, '/n', [C::class, 'any']);",
        ]);
        Assert::same(['ANY /any', 'GET /both', 'GET /some', 'PATCH /m', 'POST /both', 'POST /new', 'PUT /m'], array_keys(TempProject::handlers($doc)), 'Each constant names its method');
        $notes = TempProject::notes($doc);
        Assert::true(str_contains($notes, 'Symfony routes list an HTTP method that the symfony plugin cannot read') && str_contains($notes, 'and so does a route with no other: 2.'), 'A note counts the Symfony routes');
        Assert::true(str_contains($notes, 'Laravel routes list an HTTP method that the laravel plugin cannot read'), 'A note counts the Laravel route');
    },
    'symfony gives no ANY when the class lists a method that it cannot read' => function () use ($names): void {
        Assert::same(['GET /x/b'], $names(['C.php' => "use Symfony\\Component\\Routing\\Attribute\\Route;\n#[Route('/x', methods: [self::M])]\nclass C {\n#[Route('/a')]\npublic function a() {}\n#[Route('/b', methods: 'GET')]\npublic function b() {}\n}"]), 'Only the method that a route lists itself');
    },
    'wordpress resolves a callback that names its own class' => function (): void {
        $hooks = '';
        foreach (['[self::class, "m"]', '[static::class, "m"]', '[__CLASS__, "m"]', '"self::m"', '__CLASS__ . "::m"', 'self::m(...)', '[Plugin::class, "m"]', '$this->m(...)', '[$this, "m"]', '"static::m"', 'Plugin::m(...)'] as $i => $callback) {
            $hooks .= sprintf("add_action('h%02d', %s);\n", $i + 1, $callback);
        }
        $doc = TempProject::map(['a.php' => "namespace Shop;\nfunction boot(): void {}\nclass Base { public static function up(): void {} }\nclass Plugin extends Base {\npublic function register(): void {\n$hooks"
            . "add_action('p1', [parent::class, 'up']);\nadd_action('p2', 'parent::up');\nadd_action('f1', boot(...));\nadd_action('f2', __NAMESPACE__ . '\\boot');\nadd_action('x1', \$callback);\nadd_action('x2', 'nowhere');\n}\npublic static function m(): void {}\n}"]);
        $handlers = TempProject::handlers($doc);
        for ($i = 1; $i <= 11; $i++) {
            Assert::same('php:Shop#Plugin.m', $handlers[sprintf('action h%02d', $i)] ?? null, "The hook h$i");
        }
        Assert::same(['php:Shop#Base.up', 'php:Shop#Base.up'], [$handlers['action p1'] ?? null, $handlers['action p2'] ?? null], 'parent names the parent');
        Assert::same(['php:Shop#boot', 'php:Shop#boot'], [$handlers['action f1'] ?? null, $handlers['action f2'] ?? null], 'A function callable');
        $notes = TempProject::notes($doc);
        Assert::true(str_contains($notes, 'WordPress hooks whose callback the wordpress plugin cannot read, such as a variable, stay out: 1.'), 'A note counts the variable');
        Assert::true(str_contains($notes, 'WordPress hooks whose callback sits off the map stay out: 1.'), 'Another counts the unknown function');
    },
];
