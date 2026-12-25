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
    'a value that the reader does not read ends no block' => function () {
        $text = "a:\n    path: /a\n    options:\n        summary: >\n            Lists the books.\n              path: /no\n        utf8: true\n    controller: A::a\nb:\n    path: /b\n    methods:\n        - GET\n            more\n        - PUT\n    controller: B::b\nc: &c\n    path: /c\nd:\n    path: /d\n";
        $y = Yaml::parse($text);
        Assert::same(['a', 'b', 'c', 'd'], array_keys($y), 'Every later route stays');
        Assert::same(['path' => '/a', 'options' => ['summary' => '>', 'utf8' => 'true'], 'controller' => 'A::a'], Yaml::plain($y['a']['value']), 'The keys after the text stay');
        Assert::same(['path' => '/b', 'methods' => ['GET', 'PUT'], 'controller' => 'B::b'], Yaml::plain($y['b']['value']), 'The list goes on after a deeper line');
        Assert::same(18, $y['d']['line'], 'A later key keeps its line');
    },
    'a flow list may go on over the next lines' => function () {
        $y = Yaml::parse("a:\n  methods: [GET,\n    PUT]\n  path: /a\nb:\n  methods: [\n    GET,\n  ]\n  path: /b\nc:\n  methods: [GET\n  path: /c\nd:\n  path: [x]\n");
        Assert::same(['methods' => ['GET', 'PUT'], 'path' => '/a'], Yaml::plain($y['a']['value']), 'The lines join');
        Assert::same(['methods' => ['GET'], 'path' => '/b'], Yaml::plain($y['b']['value']), 'A last comma adds no item');
        Assert::same('/c', Yaml::plain($y['c']['value'])['path'], 'A list with no end takes no other key');
        Assert::same(['a', 'b', 'c', 'd'], array_keys($y), 'Every later route stays');
    },
    'text outside ASCII splits no line' => function () {
        $y = Yaml::parse("a:\r\n  path: /Åsa/ą/х\r\nb:\r\n  path: /b\r\n");
        Assert::same('/Åsa/ą/х', Yaml::plain($y['a']['value'])['path'], 'The path keeps its characters');
        Assert::same(3, $y['b']['line'], 'Each line counts once');
    },
    'an empty file reads as no routes' => function () {
        Assert::same([], Yaml::parse("# nothing\n"), 'A file of comments holds no routes');
    },
];
