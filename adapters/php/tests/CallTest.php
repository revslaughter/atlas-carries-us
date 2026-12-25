<?php

// Tests of how the adapter types values and resolves calls: trait rules,
// variables that depend on themselves, PHPDoc words that name classes,
// generators, promoted parameters, and calls through $this in tests.

declare(strict_types=1);

/**
 * Returns the IDs of what a method of one PHP text calls, sorted.
 *
 * @return list<string>
 */
$calls = fn (string $code, string $from): array => array_keys(TempProject::edges(TempProject::map(['a.php' => $code]), 'php:#' . $from, 'calls'));

$book = "class Book { public function open(): void {} }\nclass Summary { public function open(): void {} }\n";

return [
    'insteadof picks the trait that gives a method' => function () use ($calls): void {
        $code = "trait A { public function hello(): void {} }\ntrait B { public function hello(): void {} }\n"
            . "class T { use A, B { B::hello insteadof A; A::hello as oldHello; }\n"
            . "public function go(): void { \$this->hello(); }\npublic function old(): void { \$this->oldHello(); } }\n"
            . 'class U extends T { public function hello(): void {} public function up(): void { parent::hello(); } }';
        Assert::same(['php:#B.hello'], $calls($code, 'T.go'), 'The call reaches the trait before insteadof');
        Assert::same(['php:#A.hello'], $calls($code, 'T.old'), 'An alias reaches the trait that insteadof leaves out');
        Assert::same(['php:#B.hello'], $calls($code, 'U.up'), 'A subclass follows the same rule');
        Assert::same(['php:#B.hello' => 'exact'], TempProject::edges(TempProject::map(['a.php' => $code]), 'php:#U.hello', 'overrides'), 'So does an override');
    },
    'as gives a trait method a second name' => function () use ($calls): void {
        $code = "trait A { public function login(): void {} public function __construct() {} }\n"
            . "class T { use A { login as protected traitLogin; __construct as init; }\n"
            . "public function __construct() { \$this->init(); }\npublic function login(): void { \$this->traitLogin(); } }\n"
            . 'trait B { use A { A::login as inner; } } class V { use B; public function go(): void { $this->inner(); } }';
        Assert::same(['php:#A.login'], $calls($code, 'T.login'), 'The new name reaches the method of the trait');
        Assert::same(['php:#A.__construct'], $calls($code, 'T.__construct'), 'So does the new name of a constructor');
        Assert::same(['php:#A.login'], $calls($code, 'V.go'), 'So does a name that an inner trait gives');
    },
    'a trait off the map hides the method that it gives' => function () use ($calls): void {
        $code = "trait A { public function hello(): void {} }\nclass P { public function hi(): void {} }\n"
            . "class T extends P { use A, \\Lib\\B { \\Lib\\B::hello insteadof A; \\Lib\\B::x as hi; }\n"
            . 'public function go(): void { $this->hello(); $this->hi(); } }';
        Assert::same([], $calls($code, 'T.go'), 'Neither the trait left out nor the parent answers');
    },
    'a variable reassigned from itself keeps its type' => function () use ($calls): void {
        $code = "class Query { public function where(): static { return \$this; } public function get(): array { return []; } public function other(): Other { return new Other(); } }\n"
            . "class Other { public function get(): array { return []; } }\nclass Repo {\n"
            . "public function fluent(Query \$q): array { \$q = \$q->where(); return \$q->get(); }\n"
            . "public function fallback(?Query \$q = null): array { \$q = \$q ?? new Query(); return \$q->get(); }\n"
            . "public function pair(): array { \$a = new Query(); \$b = \$a->where(); \$a = \$b->where(); return \$b->get(); }\n"
            . "public function changed(Query \$q): array { \$q = \$q->other(); return \$q->get(); }\n"
            . "public function lost(Query \$q): array { \$q = \$q->get(); return \$q->get(); }\n"
            . "public function alone(): array { \$q = \$q->where(); return \$q->get(); }\n}";
        Assert::same(['php:#Query.get', 'php:#Query.where'], $calls($code, 'Repo.fluent'), 'A fluent call keeps the type');
        Assert::same(['php:#Query.get'], $calls($code, 'Repo.fallback'), 'A fallback of the same class keeps the type');
        Assert::same(['php:#Query.get', 'php:#Query.where'], $calls($code, 'Repo.pair'), 'So do two variables that depend on each other');
        Assert::same([], $calls($code, 'Repo.changed'), 'A value of another class ends it');
        Assert::same([], $calls($code, 'Repo.lost'), 'So does a value of no known class');
        Assert::same([], $calls($code, 'Repo.alone'), 'A variable that only depends on itself has no type');
    },
    'a declared type always names a class, whatever PHPDoc means by the word' => function (): void {
        $doc = TempProject::map(['a.php' => "namespace App;\nclass Resource { public function open(): void {} }\nclass Number { public function add(): void {} }\nclass Desk {\n"
            . "public function use(Resource \$r, Number \$n): void { \$r->open(); \$n->add(); }\n"
            . "/** @param Number \$n\n * @param resource \$r */\npublic function tag(\$n, \$r): void { \$n->add(); \$r->open(); }\n}"]);
        Assert::same(['php:App#Number' => 'exact', 'php:App#Resource' => 'exact'], TempProject::edges($doc, 'php:App#Desk.use', 'param_type'), 'The parameters point at the classes');
        Assert::same(['php:App#Number.add' => 'exact', 'php:App#Resource.open' => 'exact'], TempProject::edges($doc, 'php:App#Desk.use', 'calls'), 'The calls reach the classes');
        Assert::same(['php:App#Number.add' => 'exact'], TempProject::edges($doc, 'php:App#Desk.tag', 'calls'), 'PHPDoc means the class by Number, and the pseudo-type by resource');
    },
    'a PHPDoc word means the class that a use statement imports' => function (): void {
        $doc = TempProject::map([
            'a.php' => 'namespace Lib; class Number { public function add(): void {} }',
            'b.php' => "namespace App;\nuse Lib\\Number;\nclass Desk { /** @param Number \$n */ public function tag(\$n): void { \$n->add(); } }",
            'c.php' => "namespace Web;\nclass Desk { /** @param Number \$n */ public function tag(\$n): void { \$n->add(); } }",
        ]);
        Assert::same(['php:Lib#Number.add' => 'exact'], TempProject::edges($doc, 'php:App#Desk.tag', 'calls'), 'The import names the class');
        Assert::same([], TempProject::edges($doc, 'php:Web#Desk.tag', 'calls'), 'Without it, the word names the pseudo-type');
    },
    'a Generator holds the values of its second type argument' => function () use ($calls, $book): void {
        foreach (['Book' => 'Book', 'int, Book' => 'Book', 'int, Book, mixed, Summary' => 'Book', 'int, Book, mixed, void' => 'Book'] as $args => $want) {
            $code = $book . "class Shelf {\n/** @return \\Generator<$args> */\npublic function items() {}\npublic function read(): void { foreach (\$this->items() as \$b) { \$b->open(); } }\n}";
            Assert::same(["php:#$want.open", 'php:#Shelf.items'], $calls($code, 'Shelf.read'), "Generator<$args>");
        }
    },
    'a foreach that takes its values apart leaves their types open' => function () use ($calls, $book): void {
        foreach (['[$x, $n]', 'list($x)', "['k' => [\$x]]"] as $pattern) {
            Assert::same([], $calls($book . "class Desk { public function serve(Book \$x, array \$rows): void { foreach (\$rows as $pattern) { \$x->open(); } } }", 'Desk.serve'), "The pattern $pattern");
        }
    },
    'a call through parent keeps the class of the caller for static' => function () use ($calls): void {
        $code = "class Base { public static function make(): static { return new static(); } public function init(): void {} }\n"
            . 'class Child extends Base { public static function make(): static { $c = parent::make(); $c->init(); return $c; } public function init(): void {} public static function base(): void { Base::make()->init(); } }';
        Assert::same(['php:#Base.make', 'php:#Child.init'], $calls($code, 'Child.make'), 'parent::make() gives a Child');
        Assert::same(['php:#Base.init', 'php:#Base.make'], $calls($code, 'Child.base'), 'Base::make() gives a Base');
    },
    'a first-class callable has no class of its result' => function () use ($calls, $book): void {
        Assert::same(['php:#Shelf.pick'], $calls($book . 'class Shelf { public function pick(): Book { return new Book(); } public function go(): void { $f = $this->pick(...); $f->open(); } }', 'Shelf.go'), 'The value is a closure');
    },
    'a promoted parameter keeps its own doc comment' => function () use ($book): void {
        $doc = TempProject::map(['a.php' => $book . "class Shelf {\n/**\n * @param string \$title Not this.\n * @param int \$size How many fit.\n */\npublic function __construct(\n"
            . "/** The title of the shelf. */\npublic readonly string \$title,\n/** @var list<Book> The books on it. */\nprivate array \$books = [],\npublic int \$size = 3,\n) {}\n"
            . 'public function each(): void { foreach ($this->books as $b) { $b->open(); } } }']);
        $symbols = array_column($doc['symbols'], null, 'id');
        Assert::same('The title of the shelf.', $symbols['php:#Shelf.$title']['doc']['summary'] ?? null, 'The comment of the parameter comes first');
        Assert::same('How many fit.', $symbols['php:#Shelf.$size']['doc']['summary'] ?? null, 'Without one, the @param text serves');
        Assert::same(['php:#Book' => 'exact'], TempProject::edges($doc, 'php:#Shelf.$books', 'field_type'), 'The @var type names the class');
        Assert::same(['php:#Book.open' => 'exact'], TempProject::edges($doc, 'php:#Shelf.each', 'calls'), 'The @var type types the elements');
    },
    'a PHPUnit test records what it calls through $this' => function (): void {
        $doc = TempProject::map([
            'src/Svc.php' => 'class Svc { public function one(): void {} public function two(): void {} public function three(): void {} public function four(): void {} public function five(): void {} }',
            'tests/Base.php' => "namespace Tests;\nabstract class Base extends \\PHPUnit\\Framework\\TestCase { protected \\Svc \$base; }",
            'tests/SvcTest.php' => "namespace Tests;\nuse Svc;\nclass SvcTest extends Base {\nprivate Svc \$p;\nprivate \$made;\n/** @var Svc */\nprivate \$tagged;\n"
                . "protected function setUp(): void { \$this->p = new Svc(); \$this->made = new Svc(); }\n"
                . "public function testOne(): void { \$this->p->one(); }\npublic function testTwo(): void { \$this->svc()->two(); }\n"
                . "public function testThree(): void { \$this->made->three(); }\npublic function testFour(): void { \$this->tagged->four(); }\n"
                . "public function testFive(): void { \$this->base->five(); }\nprivate function svc(): Svc { return new Svc(); }\n}",
        ]);
        foreach (['one' => 'One', 'two' => 'Two', 'three' => 'Three', 'four' => 'Four', 'five' => 'Five'] as $method => $test) {
            Assert::same(["Tests\\SvcTest::test$test"], array_column($doc['tests']['php:#Svc.' . $method] ?? [], 'name'), "The test of Svc.$method");
        }
        Assert::same(['php:#Svc.five', 'php:#Svc.four', 'php:#Svc.one', 'php:#Svc.three', 'php:#Svc.two'], array_keys($doc['tests']), 'No class of a test file counts');
        Assert::same([], array_values(array_filter(array_column($doc['symbols'], 'id'), fn (string $id): bool => str_contains($id, 'Tests'))), 'The test classes stay off the map');
    },
];
