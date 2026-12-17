<?php

// Tests of the YAML reader on the shapes that Symfony route files use.

declare(strict_types=1);

use Acu\Php\Yaml;

return [
    'a route file reads into maps with lines' => function () {
        $text = "# Routes.\nbooks:\n    path: /books   # the list\n    controller: App\\Controller\\Books::index\n    methods: [GET, 'POST']\n\nhealth:\n  path: \"/health\"\n  methods:\n    - GET\n    - HEAD\n";
        $y = Yaml::parse($text);
        Assert::same(['books', 'health'], array_keys($y), 'Each top-level key makes a route');
        Assert::same(2, $y['books']['line'], 'A key keeps its line');
        Assert::same([
            'path' => '/books',
            'controller' => 'App\\Controller\\Books::index',
            'methods' => ['GET', 'POST'],
        ], Yaml::plain($y['books']['value']), 'Scalars, flow lists and comments read right');
        Assert::same(['path' => '/health', 'methods' => ['GET', 'HEAD']], Yaml::plain($y['health']['value']), 'Block lists and double quotes read right');
    },
    'an empty file reads as no routes' => function () {
        Assert::same([], Yaml::parse("# nothing\n"), 'A file of comments holds no routes');
    },
];
