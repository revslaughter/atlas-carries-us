<?php

// Runs the PHP adapter's tests: each tests/*Test.php file returns a map of
// test names to functions. A test fails when its function throws. It needs
// no PHPUnit, so the adapter keeps one library only.
//
//   php adapters/php/tests/run.php
//   UPDATE_GOLDEN=1 php adapters/php/tests/run.php   rewrites the golden file

declare(strict_types=1);

$autoload = dirname(__DIR__) . '/vendor/autoload.php';
if (!is_file($autoload)) {
    fwrite(STDERR, "acu-adapter-php tests: the adapter has no vendor/ folder yet; run `composer install --working-dir=adapters/php`, then run the tests again.\n");
    exit(1);
}
require $autoload;
require __DIR__ . '/Assert.php';
require __DIR__ . '/SchemaCheck.php';
require __DIR__ . '/TempProject.php';

// A warning or a notice fails the test that causes it.
set_error_handler(function (int $level, string $message, string $file, int $line): bool {
    throw new ErrorException($message, 0, $level, $file, $line);
});

$files = glob(__DIR__ . '/*Test.php') ?: [];
sort($files);
$failed = 0;
$passed = 0;
foreach ($files as $file) {
    $tests = require $file;
    foreach ($tests as $name => $test) {
        try {
            $test();
            $passed++;
        } catch (Throwable $e) {
            $failed++;
            fwrite(STDERR, sprintf("FAIL %s: %s\n  %s\n  at %s:%d\n", basename($file, '.php'), $name, str_replace("\n", "\n  ", $e->getMessage()), $e->getFile(), $e->getLine()));
        }
    }
}
printf("acu-adapter-php tests: %d passed, %d failed\n", $passed, $failed);
exit($failed === 0 ? 0 : 1);
