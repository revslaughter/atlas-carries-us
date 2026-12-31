<?php

// The first pass: finds every declaration in the mapped files and makes a
// symbol for it, with an ID from its qualified name, its members, its types
// and its doc comment. docs/plans/phase-6-php.md lists the rules.

declare(strict_types=1);

namespace Acu\Php;

use PhpParser\Modifiers;
use PhpParser\Node;
use PhpParser\Node\Expr;
use PhpParser\Node\Stmt;

/**
 * Holds every symbol of the project, keyed for lookups by name.
 */
final class Index
{
    /** @var array<string, Sym> Class-likes, keyed by lower-case fully qualified name; the first declaration wins. */
    public array $classes = [];

    /** @var array<string, Sym> Functions, keyed by lower-case fully qualified name. */
    public array $functions = [];

    /** @var array<string, Sym> Constants, keyed by fully qualified name. */
    public array $constants = [];

    /** @var array<string, Sym> The class-likes of the test files, which stay off the map, keyed as `classes`. */
    public array $testClasses = [];

    /** @var array<string, true> The fully qualified name of every class-like in the mapped files, as declared. */
    public array $declared = [];

    /** True while the index reads a test file, whose class-likes go to `testClasses`. */
    private bool $inTests = false;

    /** @var list<Sym> Every symbol, in the order the files declare them. */
    public array $syms = [];

    /** @var array<string, true> The IDs given out so far. */
    private array $ids = [];

    /** @var array<string, array{kind: string, name: string, files: list<SourceFile>}> The units, keyed by ID. */
    public array $units = [];

    /** @var array<string, SourceFile> The mapped files, keyed by path. */
    public array $files = [];

    /**
     * Indexes every mapped file of a project.
     */
    public function __construct(
        /** The project that the index covers. */
        public Project $project,
    ) {
        foreach ($project->files as $file) {
            if (!$file->isTest) {
                $this->declare($file->stmts, '');
            }
        }
        foreach ($project->files as $file) {
            $this->inTests = $file->isTest;
            if ($file->isTest) {
                $this->scopes($file);
                continue;
            }
            $this->file($file);
        }
        foreach ([...array_values($this->classes), ...array_values($this->testClasses)] as $cls) {
            $this->assignments($cls);
            $this->facade($cls);
        }
    }

    /**
     * Records the names of the class-likes among statements, conditional
     * blocks included, before any type is read: a PHPDoc word such as
     * `Number` means the class when the project has one.
     *
     * @param array<Node> $stmts
     */
    private function declare(array $stmts, string $ns): void
    {
        foreach ($stmts as $s) {
            if ($s instanceof Stmt\ClassLike && $s->name !== null) {
                $this->declared[($ns === '' ? '' : $ns . '\\') . $s->name->toString()] = true;
            } elseif ($s instanceof Stmt\Namespace_) {
                $this->declare($s->stmts, $s->name?->toString() ?? '');
            } elseif ($s instanceof Stmt\If_) {
                $this->declare($s->stmts, $ns);
                foreach ($s->elseifs as $e) {
                    $this->declare($e->stmts, $ns);
                }
                $this->declare($s->else?->stmts ?? [], $ns);
            } elseif ($s instanceof Stmt\Block || $s instanceof Stmt\Declare_) {
                $this->declare($s->stmts ?? [], $ns);
            }
        }
    }

    /**
     * Records the name scopes of a test file, and its class-likes, which
     * type the calls in its tests but make no symbols.
     */
    private function scopes(SourceFile $f): void
    {
        $f->ctx = new NameCtx('');
        $first = true;
        foreach ($f->stmts as $s) {
            if ($s instanceof Stmt\Namespace_) {
                $ctx = new NameCtx($s->name?->toString() ?? '');
                if ($first) {
                    $f->ns = $ctx->ns;
                    $f->ctx = $ctx;
                    $first = false;
                }
                $this->stmts($s->stmts, $f, $ctx);
            } else {
                $this->stmts([$s], $f, $f->ctx);
            }
        }
    }

    /**
     * Indexes one file: its unit, its doc, its scopes and its declarations.
     */
    private function file(SourceFile $f): void
    {
        $this->files[$f->path] = $f;
        $f->ctx = new NameCtx('');
        foreach ($f->stmts as $s) {
            if ($s instanceof Stmt\Namespace_) {
                $f->ns = $s->name?->toString() ?? '';
                break;
            }
        }
        $f->doc = self::fileDoc($f->stmts);
        if ($f->ns !== '') {
            $f->unit = 'php:ns:' . $f->ns;
            $this->units[$f->unit] ??= ['kind' => 'namespace', 'name' => $f->ns, 'files' => []];
        } else {
            $dir = dirname($f->path);
            $dir = $dir === '' ? '.' : $dir;
            $f->unit = 'php:dir:' . $dir;
            $this->units[$f->unit] ??= ['kind' => 'directory', 'name' => $dir === '.' ? basename($this->project->root) : $dir, 'files' => []];
        }
        $this->units[$f->unit]['files'][] = $f;
        $outer = $f->ctx;
        $firstNs = true;
        foreach ($f->stmts as $s) {
            if ($s instanceof Stmt\Namespace_) {
                $ctx = new NameCtx($s->name?->toString() ?? '');
                if ($firstNs) {
                    $f->ctx = $ctx;
                    $firstNs = false;
                }
                $this->stmts($s->stmts, $f, $ctx);
            } else {
                $this->stmts([$s], $f, $outer);
            }
        }
    }

    /**
     * Returns the file's own doc comment: the doc comment of its first
     * statement, or of the statement after `declare(strict_types=1);`,
     * unless that statement declares a symbol, which owns the comment.
     *
     * @param array<Node> $stmts
     */
    private static function fileDoc(array $stmts): ?string
    {
        foreach ($stmts as $s) {
            if (self::declares($s)) {
                return null;
            }
            $doc = $s->getDocComment()?->getText();
            if ($doc !== null || !($s instanceof Stmt\Declare_ && $s->stmts === null)) {
                return $doc;
            }
        }
        return null;
    }

    /**
     * Reports whether a statement declares a symbol, so that its doc comment belongs to it.
     */
    private static function declares(Node $s): bool
    {
        return $s instanceof Stmt\ClassLike || $s instanceof Stmt\Function_ || $s instanceof Stmt\Const_;
    }

    /**
     * Records a `use` statement in a scope and in the file's list of imports.
     */
    private function use(Node $s, SourceFile $f, NameCtx $ctx): void
    {
        if ($s instanceof Stmt\Use_) {
            foreach ($s->uses as $u) {
                $this->useItem($u->type !== Stmt\Use_::TYPE_UNKNOWN ? $u->type : $s->type, $u->name->toString(), $u->getAlias()->toString(), $u->getStartLine(), $f, $ctx);
            }
        } elseif ($s instanceof Stmt\GroupUse) {
            $prefix = $s->prefix->toString();
            foreach ($s->uses as $u) {
                $type = $u->type !== Stmt\Use_::TYPE_UNKNOWN ? $u->type : $s->type;
                $this->useItem($type, $prefix . '\\' . $u->name->toString(), $u->getAlias()->toString(), $u->getStartLine(), $f, $ctx);
            }
        }
    }

    /**
     * Records one imported name.
     */
    private function useItem(int $type, string $name, string $alias, int $line, SourceFile $f, NameCtx $ctx): void
    {
        $name = ltrim($name, '\\');
        if ($type === Stmt\Use_::TYPE_FUNCTION) {
            $ctx->functions[strtolower($alias)] = $name;
            $f->uses[] = ['function', $name, $line];
        } elseif ($type === Stmt\Use_::TYPE_CONSTANT) {
            $ctx->constants[$alias] = $name;
            $f->uses[] = ['const', $name, $line];
        } else {
            $ctx->classes[strtolower($alias)] = $name;
            $f->uses[] = ['class', $name, $line];
        }
    }

    /**
     * Indexes a list of statements of one scope, conditional blocks included.
     *
     * @param array<Node> $stmts
     */
    private function stmts(array $stmts, SourceFile $f, NameCtx $ctx): void
    {
        foreach ($stmts as $s) {
            if ($s instanceof Stmt\Use_ || $s instanceof Stmt\GroupUse) {
                $this->use($s, $f, $ctx);
            } elseif ($s instanceof Stmt\Class_ && $s->name !== null) {
                $this->classLike($s, $f, $ctx);
            } elseif ($s instanceof Stmt\Interface_ || $s instanceof Stmt\Trait_ || $s instanceof Stmt\Enum_) {
                $this->classLike($s, $f, $ctx);
            } elseif ($s instanceof Stmt\Function_) {
                $this->function($s, $f, $ctx);
            } elseif ($s instanceof Stmt\Const_) {
                foreach ($s->consts as $c) {
                    $this->constant($c->name->toString(), $c->value, $s, $f, $ctx);
                }
            } elseif ($s instanceof Stmt\Expression && $s->expr instanceof Expr\FuncCall && self::isDefine($s->expr)) {
                $arg = $s->expr->args[0]->value;
                $value = $s->expr->args[1]->value ?? null;
                if ($arg instanceof Node\Scalar\String_ && $value instanceof Expr) {
                    $this->constant($arg->value, $value, $s, $f, new NameCtx(''));
                }
            } elseif ($s instanceof Stmt\If_) {
                $this->stmts($s->stmts, $f, $ctx);
                foreach ($s->elseifs as $e) {
                    $this->stmts($e->stmts, $f, $ctx);
                }
                if ($s->else !== null) {
                    $this->stmts($s->else->stmts, $f, $ctx);
                }
            } elseif ($s instanceof Stmt\Block || ($s instanceof Stmt\Declare_ && $s->stmts !== null)) {
                $this->stmts($s->stmts, $f, $ctx);
            }
        }
    }

    /**
     * Reports whether a call is `define('NAME', value)`.
     */
    private static function isDefine(Expr\FuncCall $call): bool
    {
        return $call->name instanceof Node\Name
            && strtolower($call->name->getLast()) === 'define'
            && count($call->args) >= 2
            && $call->args[0] instanceof Node\Arg;
    }

    /**
     * Gives a symbol its ID: the qualified ID, or, when taken, the ID with the declaration's place.
     * A symbol of a test file gets an ID, but stays out of the list.
     */
    private function claim(Sym $s, string $id): void
    {
        if ($this->inTests) {
            $s->id = $id;
            return;
        }
        if (isset($this->ids[$id])) {
            $id .= '@' . $s->file->path . ':' . $s->line;
        }
        $this->ids[$id] = true;
        $s->id = $id;
        $this->syms[] = $s;
    }

    /**
     * Sets the place, the doc and the attributes of a symbol from its node.
     */
    private function place(Sym $s, Node $node): void
    {
        $s->node = $node;
        $s->line = $node->getStartLine();
        $s->endLine = $node->getEndLine();
        $doc = $node->getDocComment();
        if ($doc !== null) {
            $s->doc = new DocBlock($doc->getText());
        }
        if (property_exists($node, 'attrGroups')) {
            foreach ($node->attrGroups as $g) {
                $s->annotations[] = self::squash($s->file->text($g));
            }
        }
        if ($s->doc !== null) {
            foreach ($s->doc->all('template') as $t) {
                $name = preg_split('/\s+/', trim($t))[0] ?? '';
                if ($name !== '') {
                    $s->templates[strtolower($name)] = true;
                }
            }
        }
    }

    /**
     * Collapses runs of white space into one space.
     */
    public static function squash(string $text): string
    {
        return trim(preg_replace('/\s+/', ' ', $text) ?? $text);
    }

    /**
     * Returns a type parser for code inside a symbol: its class's `self`
     * and `parent`, and the templates of it and its class.
     */
    public function types(Sym $s): TypeParser
    {
        $cls = $s->isClassLike() ? $s : $s->owner;
        $templates = $s->templates + ($cls?->templates ?? []);
        return new TypeParser($s->ctx, $cls?->fqn, $cls?->extends, $templates, $this->declared);
    }

    /**
     * Indexes a class, interface, trait or enum, and its members.
     */
    private function classLike(Stmt\ClassLike $node, SourceFile $f, NameCtx $ctx): void
    {
        $name = $node->name->toString();
        [$kind, $lk] = match (true) {
            $node instanceof Stmt\Interface_ => ['interface', 'interface'],
            $node instanceof Stmt\Trait_ => ['trait', 'trait'],
            $node instanceof Stmt\Enum_ => ['enum', $node->scalarType !== null ? 'backed enum' : 'enum'],
            default => ['class', $node->isAbstract() ? 'abstract class' : 'class'],
        };
        $s = new Sym($kind, $lk, $name, $f, $ctx);
        $s->fqn = $ctx->ns === '' ? $name : $ctx->ns . '\\' . $name;
        $s->parent = 'php:file:' . $f->path;
        $this->place($s, $node);
        if ($node instanceof Stmt\Class_) {
            foreach ([[Modifiers::ABSTRACT, 'abstract'], [Modifiers::FINAL, 'final'], [Modifiers::READONLY, 'readonly']] as [$flag, $word]) {
                if (($node->flags & $flag) !== 0) {
                    $s->modifiers[] = $word;
                }
            }
            $s->extends = $node->extends?->toString();
            $s->interfaces = array_map(fn ($n) => $n->toString(), $node->implements);
        } elseif ($node instanceof Stmt\Interface_) {
            $s->interfaces = array_map(fn ($n) => $n->toString(), $node->extends);
        } elseif ($node instanceof Stmt\Enum_) {
            $s->interfaces = array_map(fn ($n) => $n->toString(), $node->implements);
        }
        $this->claim($s, 'php:' . $ctx->ns . '#' . $name);
        if ($this->inTests) {
            $this->testClasses[strtolower($s->fqn)] ??= $s;
        } else {
            $this->classes[strtolower($s->fqn)] ??= $s;
        }
        foreach ($node->stmts as $m) {
            if ($m instanceof Stmt\TraitUse) {
                foreach ($m->traits as $t) {
                    $s->traits[] = $t->toString();
                }
                foreach ($m->adaptations as $a) {
                    self::adaptation($s, $a);
                }
            }
        }
        foreach ($node->stmts as $m) {
            if ($m instanceof Stmt\ClassMethod) {
                $this->method($s, $m);
            } elseif ($m instanceof Stmt\Property) {
                foreach ($m->props as $p) {
                    $this->property($s, $m, $p);
                }
            } elseif ($m instanceof Stmt\ClassConst) {
                foreach ($m->consts as $c) {
                    $this->classConst($s, $m, $c);
                }
            } elseif ($m instanceof Stmt\EnumCase) {
                $this->enumCase($s, $m);
            }
        }
        $this->magic($s);
    }

    /**
     * Records one rule of a trait `use`: `T::m insteadof U` or `T::m as n`.
     * A rule that only changes the visibility names no method, so it stays out.
     */
    private static function adaptation(Sym $s, Stmt\TraitUseAdaptation $a): void
    {
        $method = strtolower($a->method->toString());
        if ($a instanceof Stmt\TraitUseAdaptation\Precedence) {
            $s->precedence[] = ['trait' => $a->trait->toString(), 'method' => $method, 'not' => array_map(fn ($n) => $n->toString(), $a->insteadof)];
        } elseif ($a instanceof Stmt\TraitUseAdaptation\Alias && $a->newName !== null) {
            $s->aliases[strtolower($a->newName->toString())] = ['trait' => $a->trait?->toString(), 'method' => $method];
        }
    }

    /**
     * Returns the visibility and other modifier words of a member's flags.
     *
     * @return list<string>
     */
    private static function words(int $flags): array
    {
        $out = [];
        if (($flags & Modifiers::PRIVATE) !== 0) {
            $out[] = 'private';
        } elseif (($flags & Modifiers::PROTECTED) !== 0) {
            $out[] = 'protected';
        } else {
            $out[] = 'public';
        }
        foreach ([[Modifiers::STATIC, 'static'], [Modifiers::ABSTRACT, 'abstract'], [Modifiers::FINAL, 'final'], [Modifiers::READONLY, 'readonly']] as [$flag, $word]) {
            if (($flags & $flag) !== 0) {
                $out[] = $word;
            }
        }
        return $out;
    }

    /**
     * Starts a member symbol of a class-like.
     */
    private function member(Sym $owner, string $kind, string $lk, string $name, Node $node, int $flags): Sym
    {
        $m = new Sym($kind, $lk, $name, $owner->file, $owner->ctx);
        $m->owner = $owner;
        $m->parent = $owner->id;
        $this->place($m, $node);
        $m->modifiers = self::words($flags);
        $m->static = in_array('static', $m->modifiers, true);
        $m->exported = $owner->exported && $m->modifiers[0] === 'public';
        return $m;
    }

    /**
     * Indexes a method, and the properties that its promoted parameters make.
     */
    private function method(Sym $owner, Stmt\ClassMethod $node): void
    {
        $name = $node->name->toString();
        $flags = $node->flags;
        if ($owner->kind === 'interface') {
            $flags &= ~Modifiers::ABSTRACT;
        }
        $isCtor = strtolower($name) === '__construct';
        $lk = $isCtor ? 'constructor' : (($flags & Modifiers::STATIC) !== 0 ? 'static method' : (($flags & Modifiers::ABSTRACT) !== 0 ? 'abstract method' : 'method'));
        $m = $this->member($owner, $isCtor ? 'constructor' : 'method', $lk, $name, $node, $flags);
        $this->callable($m, $node);
        $this->claim($m, $owner->id . '.' . $name);
        $owner->methods[strtolower($name)] ??= $m;
        if (!$isCtor) {
            return;
        }
        $docParams = [];
        foreach ($m->doc?->all('param') ?? [] as $body) {
            $p = DocBlock::typedName($body);
            $docParams[$p['name']] = $p['text'];
        }
        foreach ($node->params as $i => $param) {
            if (!$param->isPromoted() || !$param->var instanceof Expr\Variable || !is_string($param->var->name)) {
                continue;
            }
            $pname = $param->var->name;
            $p = $this->member($owner, 'property', 'promoted property', $pname, $param, $param->flags);
            $own = $this->varType($p);
            // The parameter's own comment comes first; the constructor's @param fills what it lacks.
            if (($p->doc === null || $p->doc->lines === []) && ($docParams['$' . $pname] ?? '') !== '') {
                $p->doc = new DocBlock('/** ' . $docParams['$' . $pname] . ' */');
            }
            $m->params[$i]->docType = $own ?? $m->params[$i]->docType;
            $p->type = $m->params[$i]->type;
            $p->docType = $m->params[$i]->docType;
            $this->claim($p, $owner->id . '.$' . $pname);
            $owner->props[$pname] ??= $p;
        }
    }

    /**
     * Fills a callable's parameters, return types and signature text.
     */
    private function callable(Sym $s, Node\FunctionLike $fn): void
    {
        $tp = $this->types($s);
        $docParams = [];
        foreach ($s->doc?->all('param') ?? [] as $body) {
            $p = DocBlock::typedName($body);
            if ($p['name'] !== '' && $p['type'] !== '') {
                $docParams[$p['name']] = $p['type'];
            }
        }
        foreach ($fn->getParams() as $param) {
            $name = $param->var instanceof Expr\Variable && is_string($param->var->name) ? '$' . $param->var->name : '$?';
            $type = $param->type !== null ? $tp->parseDeclared($s->file->text($param->type)) : null;
            $docType = isset($docParams[$name]) ? $tp->parse($docParams[$name]) : null;
            $default = $param->default !== null ? self::squash($s->file->text($param->default)) : null;
            $s->params[] = new Param($name, $type, $docType, $default, $param->variadic);
        }
        $ret = $fn->getReturnType();
        if ($ret !== null) {
            $s->returnType = $tp->parseDeclared($s->file->text($ret));
        }
        foreach ($s->doc?->all('return') ?? [] as $body) {
            [$type] = DocBlock::splitType($body);
            if ($type !== '') {
                $s->docReturn = $tp->parse($type);
                break;
            }
        }
        $s->signature = self::signature($s->file, $fn);
    }

    /**
     * Returns a declaration as written from its first word to its body,
     * attributes and comments left out, with white space collapsed.
     */
    public static function signature(SourceFile $f, Node $node): string
    {
        $start = $node->getStartFilePos();
        if (property_exists($node, 'attrGroups') && $node->attrGroups !== []) {
            $start = $node->attrGroups[count($node->attrGroups) - 1]->getEndFilePos() + 1;
        }
        // PHP's own tokens tell a quote or a bracket in code from one in a comment or a string.
        $text = '';
        $depth = 0;
        foreach (array_slice(\PhpToken::tokenize('<?php ' . $f->slice($start, $node->getEndFilePos())), 1) as $token) {
            if ($token->is([T_COMMENT, T_DOC_COMMENT])) {
                $text .= ' ';
                continue;
            }
            if ($depth === 0 && $token->is(['{', ';', T_DOUBLE_ARROW])) {
                break;
            }
            if ($token->is(['(', '[', T_ATTRIBUTE])) {
                $depth++;
            } elseif ($token->is([')', ']'])) {
                $depth--;
            } elseif ($token->is(',')) {
                $text = rtrim($text);
            }
            $text .= $token->text;
        }
        $text = self::squash($text);
        $text = str_replace(['( ', ' )', ', )'], ['(', ')', ')'], $text);
        return rtrim($text, ', ');
    }

    /**
     * Indexes one property of a property declaration.
     */
    private function property(Sym $owner, Stmt\Property $node, Node $item): void
    {
        $name = $item->name->toString();
        $static = ($node->flags & Modifiers::STATIC) !== 0;
        $p = $this->member($owner, 'property', $static ? 'static property' : 'property', $name, $node, $node->flags);
        $p->line = $item->getStartLine();
        if ($node->type !== null) {
            $p->type = $this->types($p)->parseDeclared($owner->file->text($node->type));
        }
        $p->docType = $this->varType($p);
        if ($item->default !== null) {
            $p->value = self::cut(self::squash($owner->file->text($item->default)));
        }
        $this->claim($p, $owner->id . '.$' . $name);
        $owner->props[$name] ??= $p;
    }

    /**
     * Returns the type that the `@var` tag of a property's comment gives it, if any.
     */
    private function varType(Sym $p): ?Type
    {
        foreach ($p->doc?->all('var') ?? [] as $body) {
            $v = DocBlock::typedName($body);
            if ($v['type'] !== '' && ($v['name'] === '' || $v['name'] === '$' . $p->name)) {
                return $this->types($p)->parse($v['type']);
            }
        }
        return null;
    }

    /**
     * Cuts a value to 80 characters. It counts UTF-8 characters without
     * mbstring, which the official PHP image lacks.
     */
    public static function cut(string $text): string
    {
        $chars = preg_split('//u', $text, -1, PREG_SPLIT_NO_EMPTY);
        if ($chars === false) {
            $chars = str_split($text);
        }
        return count($chars) <= 80 ? $text : implode('', array_slice($chars, 0, 79)) . '…';
    }

    /**
     * Indexes one class constant.
     */
    private function classConst(Sym $owner, Stmt\ClassConst $node, Node\Const_ $c): void
    {
        $name = $c->name->toString();
        $m = $this->member($owner, 'constant', 'class constant', $name, $node, $node->flags);
        $m->line = $c->getStartLine();
        $m->value = self::cut(self::squash($owner->file->text($c->value)));
        if ($node->type !== null) {
            $m->type = $this->types($m)->parseDeclared($owner->file->text($node->type));
        }
        $this->claim($m, $owner->id . '.' . $name);
        $owner->consts[$name] ??= $m;
    }

    /**
     * Indexes one enum case.
     */
    private function enumCase(Sym $owner, Stmt\EnumCase $node): void
    {
        $name = $node->name->toString();
        $m = $this->member($owner, 'constant', 'enum case', $name, $node, 0);
        $m->modifiers = [];
        $m->exported = $owner->exported;
        if ($node->expr !== null) {
            $m->value = self::cut(self::squash($owner->file->text($node->expr)));
        }
        $this->claim($m, $owner->id . '.' . $name);
        $owner->consts[$name] ??= $m;
    }

    /**
     * Adds the members that the class's `@property` and `@method` tags declare
     * and its code does not.
     */
    private function magic(Sym $owner): void
    {
        if ($owner->doc === null) {
            return;
        }
        $tp = $this->types($owner);
        foreach ($owner->doc->tags as $tag) {
            $tagName = strtolower($tag['name']);
            if (in_array($tagName, ['property', 'property-read', 'property-write'], true)) {
                $v = DocBlock::typedName($tag['body']);
                $name = ltrim($v['name'], '$');
                if ($name === '' || isset($owner->props[$name])) {
                    continue;
                }
                $p = $this->magicMember($owner, 'property', 'magic property', $name, $v['text']);
                if ($tagName !== 'property') {
                    $p->modifiers[] = $tagName === 'property-read' ? 'read-only' : 'write-only';
                }
                if ($v['type'] !== '') {
                    $p->docType = $tp->parse($v['type']);
                }
                $this->claim($p, $owner->id . '.$' . $name);
                $owner->props[$name] = $p;
            } elseif ($tagName === 'method') {
                $m = self::parseMethodTag($tag['body']);
                if ($m === null || isset($owner->methods[strtolower($m['name'])])) {
                    continue;
                }
                $s = $this->magicMember($owner, 'method', 'magic method', $m['name'], $m['text']);
                if ($m['static']) {
                    $s->modifiers[] = 'static';
                    $s->static = true;
                }
                if ($m['return'] !== '') {
                    $s->docReturn = $tp->parse($m['return']);
                }
                foreach ($m['params'] as $param) {
                    $s->params[] = new Param($param['name'], null, $param['type'] !== '' ? $tp->parse($param['type']) : null, $param['default'], $param['rest']);
                }
                $s->signature = $m['signature'];
                $this->claim($s, $owner->id . '.' . $m['name']);
                $owner->methods[strtolower($m['name'])] = $s;
            }
        }
    }

    /**
     * Starts a member that a PHPDoc tag of its class declares.
     */
    private function magicMember(Sym $owner, string $kind, string $lk, string $name, string $text): Sym
    {
        $m = new Sym($kind, $lk, $name, $owner->file, $owner->ctx);
        $m->owner = $owner;
        $m->parent = $owner->id;
        $m->line = $owner->line;
        $m->endLine = $owner->line;
        $m->magic = true;
        $m->modifiers = ['public', 'magic'];
        $m->exported = $owner->exported;
        if (trim($text) !== '') {
            $m->doc = new DocBlock('/** ' . $text . ' */');
        }
        return $m;
    }

    /**
     * Parses a `@method` body: `[static] [ReturnType] name(params) [text]`.
     *
     * @return array{name: string, static: bool, return: string, params: list<array{name: string, type: string, default: ?string, rest: bool}>, text: string, signature: string}|null
     */
    public static function parseMethodTag(string $body): ?array
    {
        $body = trim(preg_replace('/\s+/', ' ', $body) ?? $body);
        $open = strpos($body, '(');
        if ($open === false) {
            return null;
        }
        $head = rtrim(substr($body, 0, $open));
        $depth = 0;
        $close = null;
        for ($i = $open; $i < strlen($body); $i++) {
            if ($body[$i] === '(') {
                $depth++;
            } elseif ($body[$i] === ')') {
                $depth--;
                if ($depth === 0) {
                    $close = $i;
                    break;
                }
            }
        }
        if ($close === null) {
            return null;
        }
        $words = preg_split('/\s+/', $head) ?: [];
        $name = array_pop($words) ?? '';
        if (preg_match('/^[A-Za-z_][A-Za-z0-9_]*$/', $name) !== 1) {
            return null;
        }
        // A first word "static" makes the method static, as phpDocumentor
        // reads it, also when no return type follows.
        $static = $words !== [] && strtolower($words[0]) === 'static';
        if ($static) {
            array_shift($words);
        }
        $return = implode(' ', $words);
        $params = [];
        $inner = substr($body, $open + 1, $close - $open - 1);
        foreach (self::splitParams($inner) as $p) {
            if (preg_match('/^(.*?)\s*(\.\.\.)?\s*&?\s*(\$[A-Za-z_][A-Za-z0-9_]*)\s*(?:=\s*(.*))?$/', trim($p), $m) === 1) {
                $params[] = ['name' => $m[3], 'type' => trim($m[1]), 'default' => isset($m[4]) && $m[4] !== '' ? trim($m[4]) : null, 'rest' => $m[2] !== ''];
            }
        }
        return [
            'name' => $name,
            'static' => $static,
            'return' => $return,
            'params' => $params,
            'text' => trim(substr($body, $close + 1)),
            'signature' => trim(substr($body, 0, $close + 1)),
        ];
    }

    /**
     * Splits a parameter list at the commas outside brackets.
     *
     * @return list<string>
     */
    private static function splitParams(string $inner): array
    {
        $out = [];
        $depth = 0;
        $cur = '';
        for ($i = 0; $i < strlen($inner); $i++) {
            $c = $inner[$i];
            if ($c === '<' || $c === '(' || $c === '[' || $c === '{') {
                $depth++;
            } elseif ($c === '>' || $c === ')' || $c === ']' || $c === '}') {
                $depth--;
            } elseif ($c === ',' && $depth === 0) {
                $out[] = $cur;
                $cur = '';
                continue;
            }
            $cur .= $c;
        }
        if (trim($cur) !== '') {
            $out[] = $cur;
        }
        return $out;
    }

    /**
     * Indexes a function.
     */
    private function function(Stmt\Function_ $node, SourceFile $f, NameCtx $ctx): void
    {
        if ($this->inTests) {
            return;
        }
        $name = $node->name->toString();
        $s = new Sym('function', 'function', $name, $f, $ctx);
        $s->fqn = $ctx->ns === '' ? $name : $ctx->ns . '\\' . $name;
        $s->parent = 'php:file:' . $f->path;
        $this->place($s, $node);
        $this->callable($s, $node);
        $this->claim($s, 'php:' . $ctx->ns . '#' . $name);
        $this->functions[strtolower($s->fqn)] ??= $s;
    }

    /**
     * Indexes a constant from `const` or `define()`.
     */
    private function constant(string $name, Expr $value, Node $node, SourceFile $f, NameCtx $ctx): void
    {
        if ($this->inTests) {
            return;
        }
        $fqn = $ctx->ns === '' ? $name : $ctx->ns . '\\' . $name;
        $parts = explode('\\', $fqn);
        $short = array_pop($parts);
        $ns = implode('\\', $parts);
        $s = new Sym('constant', 'constant', $short, $f, $ctx);
        $s->fqn = $fqn;
        $s->parent = 'php:file:' . $f->path;
        $this->place($s, $node);
        $s->value = self::cut(self::squash($f->text($value)));
        $this->claim($s, 'php:' . $ns . '#' . $short);
        $this->constants[$fqn] ??= $s;
    }

    /**
     * Records, for each property without a type, the classes that its
     * class's methods assign to it: `$this->x = new X` or a typed parameter.
     */
    private function assignments(Sym $cls): void
    {
        foreach ($cls->methods as $m) {
            if (!$m->node instanceof Stmt\ClassMethod || $m->node->stmts === null) {
                continue;
            }
            $params = [];
            foreach ($m->params as $p) {
                $params[$p->name] = $p->valueType()?->single;
            }
            Walk::nodes($m->node->stmts, function (Node $n) use ($cls, $params): void {
                if (!$n instanceof Expr\Assign || !$n->var instanceof Expr\PropertyFetch) {
                    return;
                }
                $target = $n->var;
                if (!$target->var instanceof Expr\Variable || $target->var->name !== 'this' || !$target->name instanceof Node\Identifier) {
                    return;
                }
                $prop = $cls->props[$target->name->toString()] ?? null;
                if ($prop === null || $prop->type !== null || $prop->docType !== null) {
                    return;
                }
                $value = null;
                if ($n->expr instanceof Expr\New_ && $n->expr->class instanceof Node\Name) {
                    $value = self::className($n->expr->class, $cls);
                } elseif ($n->expr instanceof Expr\Variable && is_string($n->expr->name)) {
                    $value = $params['$' . $n->expr->name] ?? null;
                    if ($value === Type::RECEIVER) {
                        $value = null;
                    }
                }
                $prop->assigned[] = $value;
            });
        }
    }

    /**
     * Resolves a class name node, with `self`, `static` and `parent` taken from a class.
     */
    public static function className(Node\Name $name, ?Sym $cls): ?string
    {
        $lower = strtolower($name->toString());
        if ($lower === 'self' || $lower === 'static') {
            return $cls?->fqn;
        }
        if ($lower === 'parent') {
            return $cls?->extends;
        }
        return $name->toString();
    }

    /**
     * Records the class behind a facade of the project: a class whose
     * `getFacadeAccessor()` returns `X::class`.
     */
    private function facade(Sym $cls): void
    {
        $m = $cls->methods['getfacadeaccessor'] ?? null;
        if ($m === null || !$m->node instanceof Stmt\ClassMethod || $cls->extends === null) {
            return;
        }
        foreach ($m->node->stmts ?? [] as $s) {
            if ($s instanceof Stmt\Return_ && $s->expr instanceof Expr\ClassConstFetch
                && $s->expr->class instanceof Node\Name && $s->expr->name instanceof Node\Identifier
                && strtolower($s->expr->name->toString()) === 'class') {
                $cls->facadeTarget = self::className($s->expr->class, $cls);
                return;
            }
        }
    }
}
