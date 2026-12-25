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
    'an option phpVersion that names no version stops the run' => function () use ($start): void {
        $root = dirname(__DIR__) . '/testdata/fixture';
        foreach (['"abc"', '"7.4abc"', '"5.6"', '"9.0"', '7.4', '8.0', 'true'] as $value) {
            [$code, $out, $err] = $start([], '{"protocol":1,"root":' . json_encode($root) . ',"options":{"phpVersion":' . $value . '}}');
            Assert::same(2, $code, "The exit code is 2 for $value");
            Assert::same('', $out, "No document reaches standard output for $value");
            Assert::same("acu-adapter-php: the option phpVersion is $value; give a version from \"7.0\" to \"8.6\" in quotes, such as \"7.4\", or leave the option out for the newest grammar.\n", $err, "The message names $value and the versions that work");
        }
    },
    'an option phpVersion from 7.0 to 8.6 runs' => function () use ($start): void {
        $root = dirname(__DIR__) . '/testdata/fixture/routes';
        foreach (['7.0', '7.4', '8.6'] as $value) {
            [$code, , $err] = $start([], '{"protocol":1,"root":' . json_encode($root) . ',"options":{"phpVersion":"' . $value . '"}}');
            Assert::same([0, ''], [$code, $err], "The run with $value succeeds");
        }
    },
];
