<?php

// Tests of the signature text: it ends before the body, whatever the
// comments and the strings between hold.

declare(strict_types=1);

use Acu\Php\Index;
use Acu\Php\SourceFile;
use PhpParser\ParserFactory;

/**
 * Returns the signature of the first statement of a PHP text.
 */
$signature = function (string $code): string {
    $code = "<?php\n" . $code;
    $stmts = (new ParserFactory())->createForNewestSupportedVersion()->parse($code) ?? [];
    return Index::signature(new SourceFile('a.php', 'a.php', $code, false), $stmts[0]);
};

return [
    'a quote or a bracket in a comment ends no signature late' => function () use ($signature): void {
        Assert::same('function f($x, $y = 1): int', $signature("function f(\$x, // don't pass null\n    \$y = 1 # nor \"this\n): int { return 1; }"), 'Line comments stay out');
        Assert::same('function h(int $x)', $signature('function h(int $x /* see (1 */) { return "body"; }'), 'A bracket in a comment counts for nothing');
        Assert::same('function g(int $x, int $y)', $signature("function g(int \$x /* { */, /** [ */ int \$y)\n// it's the body\n{ }"), 'Comments leave no space before a comma');
    },
    'a quote or a bracket in a string ends no signature early' => function () use ($signature): void {
        Assert::same('function f($x = \'// ({\', $y = "it\'s [")', $signature('function f($x = \'// ({\', $y = "it\'s [") { return 1; }'), 'Strings stay as written');
    },
    'attributes on parameters keep the brackets even' => function () use ($signature): void {
        Assert::same('function f(#[Secret([1])] string $key): array', $signature("#[Pure] // don't\nfunction f(#[Secret([1])] string \$key): array { return []; }"), 'The body stays out');
    },
];
