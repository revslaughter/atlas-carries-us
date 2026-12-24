<?php

// Tests of the command line: what the adapter does when a run cannot start.

declare(strict_types=1);

$bin = dirname(__DIR__) . '/bin/acu-adapter-php';

/**
 * Runs the adapter and returns its exit code, standard output and standard error.
 *
 * @param list<string> $args
 * @return array{int, string, string}
 */
$start = function (array $args, string $input = '') use ($bin): array {
    $process = proc_open([PHP_BINARY, $bin, ...$args], [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);
    fwrite($pipes[0], $input);
    fclose($pipes[0]);
    $out = (string) stream_get_contents($pipes[1]);
    $err = (string) stream_get_contents($pipes[2]);
    return [proc_close($process), $out, $err];
};

/**
 * Checks that a run stopped with one message that names the missing root, and wrote no map.
 *
 * @param array{int, string, string} $result
 */
$refused = function (array $result): void {
    [$code, $out, $err] = $result;
    Assert::same(1, $code, 'The exit code is 1');
    Assert::same('', $out, 'No document reaches standard output');
    Assert::same("acu-adapter-php: the root /nonexistent is no folder; pass the folder that holds the code.\n", $err, 'The message names the root');
};

return [
    'a --root that does not exist stops the run' => function () use ($start, $refused): void {
        $refused($start(['--root', '/nonexistent']));
    },
    'a request whose root does not exist stops the run' => function () use ($start, $refused): void {
        $refused($start([], '{"protocol":1,"root":"/nonexistent"}'));
    },
];
