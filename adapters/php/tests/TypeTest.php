<?php

// Tests of the type parser: the class names a type mentions, and the one
// class that types a value.

declare(strict_types=1);

use Acu\Php\Index;
use Acu\Php\NameCtx;
use Acu\Php\Type;
use Acu\Php\TypeParser;

$ctx = new NameCtx('Lending');
$ctx->classes['collection'] = 'Illuminate\\Support\\Collection';
$ctx->classes['store'] = 'Lending\\Store\\Store';
$parser = new TypeParser($ctx, 'Lending\\Library', 'Lending\\Base', ['t' => true]);

return [
    'a nullable class types its value' => function () use ($parser) {
        $t = $parser->parse('?Store');
        Assert::same(['Lending\\Store\\Store'], $t->names, '?Store names the imported Store');
        Assert::same('Lending\\Store\\Store', $t->single, '?Store types a value as Store');
    },
    'null and false leave a union' => function () use ($parser) {
        Assert::same('Lending\\Book', $parser->parse('Book|null')->single, 'Book|null types a Book');
        Assert::same('Lending\\Book', $parser->parse('false | Book')->single, 'false|Book types a Book');
        Assert::same(null, $parser->parse('Book|Loan')->single, 'Book|Loan types no one class');
    },
    'generics name each class and type the elements' => function () use ($parser) {
        $t = $parser->parse('Collection<int, Book>');
        Assert::same(['Illuminate\\Support\\Collection', 'Lending\\Book'], $t->names, 'A generic names its arguments');
        Assert::same('Illuminate\\Support\\Collection', $t->single, 'The value holds the collection');
        Assert::same('Lending\\Book', $t->elem, 'The elements hold books');
        Assert::same('Lending\\Book', $parser->parse('list<Book>')->elem, 'list<Book> holds books');
        Assert::same('Lending\\Book', $parser->parse('\\Lending\\Book[]')->elem, 'Book[] holds books');
        Assert::same(null, $parser->parse('array<string, mixed>')->elem, 'array<string, mixed> holds no class');
    },
    'keywords, templates and static name no class' => function () use ($parser) {
        Assert::same([], $parser->parse('int|string|T|array-key|class-string')->names, 'Keywords and templates name nothing');
        Assert::same(Type::RECEIVER, $parser->parse('static')->single, 'static takes the receiver');
        Assert::same('Lending\\Library', $parser->parse('self')->single, 'self names the class');
        Assert::same('Lending\\Base', $parser->parse('parent')->single, 'parent names the parent');
    },
    'shapes and callables still name their classes' => function () use ($parser) {
        Assert::same(['Lending\\Book', 'Lending\\Loan'], $parser->parse('array{book: Book, loans?: list<Loan>}')->names, 'An array shape names its value types');
        Assert::same(['Closure', 'Lending\\Book', 'Lending\\Loan'], $parser->parse('\\Closure(Book): Loan')->names, 'A callable type names its parameter and result');
    },
    'a @method tag parses into its parts' => function () {
        $m = Index::parseMethodTag('static Library open(Store $store, int ...$ids = []) Opens one.');
        Assert::same('open', $m['name'], 'The name comes before the parameters');
        Assert::same(true, $m['static'], 'A first word static makes it static');
        Assert::same('Library', $m['return'], 'The return type comes before the name');
        Assert::same(['$store', '$ids'], array_column($m['params'], 'name'), 'Each parameter keeps its $');
        Assert::same(true, $m['params'][1]['rest'], '... marks a rest parameter');
        Assert::same('Opens one.', $m['text'], 'The text follows the parameters');
    },
];
