<?php

// Tests of the command line: what the adapter does when a run cannot start,
// and what it writes to standard output and standard error.

declare(strict_types=1);

$bin = dirname(__DIR__) . '/bin/acu-adapter-php';

/**
 * Runs the adapter and returns its exit code, standard output and standard error.
 *
 * @param list<string> $args
 * @param list<string> $ini Settings of PHP for the run, such as `memory_limit=16M`.
 * @return array{int, string, string}
 */
$start = function (array $args, string $input = '', array $ini = []) use ($bin): array {
    $settings = [];
    foreach ($ini as $setting) {
        array_push($settings, '-d', $setting);
    }
    $process = proc_open([PHP_BINARY, ...$settings, $bin, ...$args], [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);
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
    'an unknown plugin name stops the run' => function () use ($start): void {
        $root = dirname(__DIR__) . '/testdata/fixture/routes';
        [$code, $out, $err] = $start([], '{"protocol":1,"root":' . json_encode($root) . ',"entryPoints":[{"plugin":"rails"}]}');
        Assert::same([2, ''], [$code, $out], 'The run fails and writes no document');
        Assert::true(str_starts_with($err, 'acu-adapter-php: ') && str_contains($err, 'rails'), 'The message names the program and the plugin: ' . $err);
    },
    'standard input that is not JSON stops the run' => function () use ($start): void {
        [$code, $out, $err] = $start([], 'not json');
        Assert::same([2, ''], [$code, $out], 'The run fails and writes no document');
        Assert::true(str_starts_with($err, 'acu-adapter-php: standard input holds no JSON request'), 'The message names the program: ' . $err);
    },
    'a wrong protocol number stops the run' => function () use ($start): void {
        foreach (['{"protocol":2}', '{"protocol":"1"}', '{}'] as $request) {
            [$code, $out, $err] = $start([], $request);
            Assert::same([2, ''], [$code, $out], "The run with $request fails and writes no document");
            Assert::true(str_starts_with($err, 'acu-adapter-php: the request speaks protocol '), 'The message names the program: ' . $err);
        }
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
    'a run outgrows the memory limit of PHP' => function () use ($start): void {
        $code = "<?php\nclass A {\n";
        for ($i = 0; $i < 3000; $i++) {
            $code .= "    public function m$i(int \$a, string \$b): array { return [\$a, \$b, [\$a + 1, \$b . 'x']]; }\n";
        }
        TempProject::with(['a.php' => $code . '}'], function (string $root) use ($start): void {
            [$code, $out, $err] = $start(['--root', $root], '', ['memory_limit=16M']);
            Assert::same([0, ''], [$code, $err], 'The run succeeds');
            Assert::same(3001, count(json_decode($out, true)['symbols'] ?? []), 'The document holds each symbol');
        });
    },
    'a file that nobody can read stays out with a note' => function () use ($start): void {
        TempProject::with(['src/A.php' => '<?php class A {}'], function (string $root) use ($start): void {
            symlink('/nonexistent/x.php', $root . '/src/config.php');
            [$code, $out, $err] = $start(['--root', $root], '', ['display_errors=1']);
            Assert::same([0, ''], [$code, $err], 'The run succeeds');
            $doc = json_decode($out, true);
            Assert::true(is_array($doc), 'Standard output holds the document only');
            Assert::same(['php:#A'], array_column($doc['symbols'], 'id'), 'The other file stays on the map');
            Assert::same(false, in_array('php:file:src/config.php', array_column($doc['containers'], 'id'), true), 'The broken link makes no file');
            Assert::true(str_contains(TempProject::notes($doc), 'src/config.php (a link to a file that does not exist)'), 'A note names the link and the reason');
        });
    },
    'a warning of PHP goes to standard error' => function () use ($bin): void {
        // The file that PHP loads first causes a warning when the program ends.
        TempProject::with(['late.php' => '<?php register_shutdown_function(function () { echo $undefined; });'], function (string $root) use ($bin): void {
            $process = proc_open([PHP_BINARY, '-d', 'display_errors=1', '-d', 'log_errors=0', '-d', 'auto_prepend_file=' . $root . '/late.php', $bin, '--root', $root], [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);
            fclose($pipes[0]);
            $out = (string) stream_get_contents($pipes[1]);
            $err = (string) stream_get_contents($pipes[2]);
            proc_close($process);
            Assert::true(is_array(json_decode($out, true)), 'Standard output holds the document only');
            Assert::true(str_contains($err, 'Undefined variable'), 'Standard error holds the warning');
        });
    },
];
