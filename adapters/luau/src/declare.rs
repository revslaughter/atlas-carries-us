//! The first pass: declares each file's symbols from its top-level
//! statements. Names get their meaning later, in `resolve.rs`.

use std::collections::BTreeSet;

use full_moon::ast::luau::{
    LuauAttribute, TypeDeclaration, TypeField, TypeFieldKey, TypeFunction, TypeInfo, TypeSpecifier,
};
use full_moon::ast::{
    Ast, Call, Expression, Field, FunctionArgs, FunctionBody, Index, LastStmt, Prefix, Stmt,
    Suffix, TableConstructor, Var,
};
use full_moon::node::Node;
use full_moon::tokenizer::{TokenReference, TokenType};

use crate::program::{Program, Role, Shape, Sym, SymIx};
use crate::rojo::script_name;

/// Returns a token's text without the white space around it.
pub fn text(t: &TokenReference) -> String {
    t.token().to_string()
}

/// Returns the byte where a token starts.
pub fn byte(t: &TokenReference) -> usize {
    t.token().start_position().bytes()
}

/// Returns the first and last line of a node.
pub fn lines(n: &impl Node) -> (usize, usize) {
    n.range().map_or((1, 1), |(a, b)| (a.line(), b.line()))
}

/// Returns a node's text as written, on one line.
pub fn source(src: &str, n: &impl Node) -> String {
    let Some((a, b)) = n.range() else {
        return String::new();
    };
    one_line(closed(src, a.bytes(), b.bytes()))
}

/// Cuts a piece out of a file, and adds the brackets that close it: the
/// parser leaves them out of the range of a table or a generic type.
pub fn closed(src: &str, start: usize, end: usize) -> &str {
    let piece = src.get(start..end).unwrap_or("");
    let mut open = Vec::new();
    let mut before = ' ';
    for c in piece.chars() {
        match c {
            '(' => open.push(')'),
            '{' => open.push('}'),
            '[' => open.push(']'),
            '<' => open.push('>'),
            '>' if before == '-' => {}
            _ if open.last() == Some(&c) => {
                open.pop();
            }
            _ => {}
        }
        before = c;
    }
    let mut to = end;
    while let Some(c) = open.pop() {
        // A last comma may stand before the bracket.
        let gap = |x: char| !x.is_whitespace() && x != ',';
        match src.get(to..).and_then(|rest| rest.find(gap)) {
            Some(i) if src[to + i..].starts_with(c) => to += i + 1,
            _ => break,
        }
    }
    src.get(start..to).unwrap_or(piece)
}

/// Joins the lines of a piece of code with single spaces.
pub fn one_line(s: &str) -> String {
    let joined = s.split_whitespace().collect::<Vec<_>>().join(" ");
    joined
        .replace("( ", "(")
        .replace(", )", ")")
        .replace(" )", ")")
        .replace(", }", " }")
}

/// Returns the text of a string literal.
pub fn string(e: &Expression) -> Option<String> {
    match strip(e) {
        Expression::String(t) => literal(t),
        _ => None,
    }
}

/// Returns the text inside a string token.
pub fn literal(t: &TokenReference) -> Option<String> {
    match t.token().token_type() {
        TokenType::StringLiteral { literal, .. } => Some(literal.to_string()),
        _ => None,
    }
}

/// Removes the parentheses and type casts around an expression.
pub fn strip(e: &Expression) -> &Expression {
    match e {
        Expression::Parentheses { expression, .. } => strip(expression),
        Expression::TypeAssertion { expression, .. } => strip(expression),
        _ => e,
    }
}

/// Lists the arguments of a call in parentheses.
pub fn arguments(args: &FunctionArgs) -> Vec<&Expression> {
    match args {
        FunctionArgs::Parentheses { arguments, .. } => arguments.iter().collect(),
        _ => Vec::new(),
    }
}

/// Splits an expression into its first part and the steps after it.
pub fn chain(e: &Expression) -> Option<(&Prefix, Vec<&Suffix>)> {
    match strip(e) {
        Expression::FunctionCall(c) => Some((c.prefix(), c.suffixes().collect())),
        Expression::Var(Var::Expression(v)) => Some((v.prefix(), v.suffixes().collect())),
        _ => None,
    }
}

/// Finds the table literal that an expression stands for, through
/// `table.freeze(…)` and `setmetatable(…, …)`.
fn table_literal(e: &Expression) -> Option<&TableConstructor> {
    match wrapped(e) {
        Expression::TableConstructor(t) => Some(t),
        _ => None,
    }
}

/// Looks through `table.freeze(…)` and `setmetatable(…, …)`, which return
/// their first argument.
fn wrapped(e: &Expression) -> &Expression {
    let e = strip(e);
    if let Some((Prefix::Name(n), steps)) = chain(e) {
        let args = match steps.as_slice() {
            [Suffix::Call(Call::AnonymousCall(a))] if text(n) == "setmetatable" => a,
            [Suffix::Index(Index::Dot { name, .. }), Suffix::Call(Call::AnonymousCall(a))]
                if text(n) == "table" && text(name) == "freeze" =>
            {
                a
            }
            _ => return e,
        };
        return match args {
            FunctionArgs::Parentheses { arguments, .. } => {
                arguments.iter().next().map_or(e, wrapped)
            }
            _ => e,
        };
    }
    e
}

/// Reports whether an expression only names something that lives elsewhere:
/// `require(…)`, a service, or an instance of the tree. A local that holds
/// one makes no symbol; it gives a short name to something else.
fn reference(e: &Expression, known: &BTreeSet<String>, declared: &BTreeSet<String>) -> bool {
    const STEPS: [&str; 4] = [
        "GetService",
        "WaitForChild",
        "FindFirstChild",
        "FindFirstAncestor",
    ];
    if let Expression::Var(Var::Name(n)) = strip(e) {
        return known.contains(&text(n));
    }
    let Some((first, steps)) = chain(e) else {
        return false;
    };
    let mut steps = steps.as_slice();
    match first {
        Prefix::Name(n) if text(n) == "require" => steps = &steps[1.min(steps.len())..],
        Prefix::Name(n) => {
            let n = text(n);
            if declared.contains(&n) && !known.contains(&n) {
                return false;
            }
        }
        Prefix::Expression(inner) => {
            let require =
                matches!(strip(inner), Expression::Var(Var::Name(n)) if text(n) == "require");
            if require {
                steps = &steps[1.min(steps.len())..];
            } else if !reference(inner, known, declared) {
                return false;
            }
        }
        _ => return false,
    }
    steps.iter().all(|s| match s {
        Suffix::Index(Index::Dot { .. }) => true,
        Suffix::Call(Call::MethodCall(m)) => STEPS.contains(&text(m.name()).as_str()),
        _ => false,
    })
}

/// Reports whether a name reads as a constant: capitals, digits and "_".
fn capitals(name: &str) -> bool {
    name.chars().any(|c| c.is_ascii_uppercase()) && !name.chars().any(|c| c.is_ascii_lowercase())
}

/// Writes attributes as the code does, such as "@native".
fn attributes<'a>(list: impl Iterator<Item = &'a LuauAttribute>) -> Vec<String> {
    list.map(|a| format!("@{}", text(a.name()))).collect()
}

/// Splits a `Var` into its names, when it holds only names and dots.
fn dotted(v: &Var) -> Option<Vec<&TokenReference>> {
    match v {
        Var::Name(n) => Some(vec![n]),
        Var::Expression(v) => {
            let Prefix::Name(first) = v.prefix() else {
                return None;
            };
            let mut out = vec![first];
            for s in v.suffixes() {
                match s {
                    Suffix::Index(Index::Dot { name, .. }) => out.push(name),
                    _ => return None,
                }
            }
            Some(out)
        }
        _ => None,
    }
}

/// Declares the symbols of one file.
pub struct Declarer<'a> {
    /// Collects the symbols.
    pub p: &'a mut Program,
    /// The file, by index.
    pub f: usize,
    /// The names at the top of the file and their symbols.
    top: std::collections::BTreeMap<String, SymIx>,
    /// Names of locals that only refer to something elsewhere.
    known: BTreeSet<String>,
    /// Every name that the file declares so far.
    declared: BTreeSet<String>,
}

/// Declares every symbol of a file.
pub fn declare(p: &mut Program, f: usize, ast: &Ast) {
    Declarer {
        p,
        f,
        top: Default::default(),
        known: ["script", "game", "workspace"].map(String::from).into(),
        declared: BTreeSet::new(),
    }
    .run(ast);
}

impl Declarer<'_> {
    /// Adds a symbol at a node of the syntax tree.
    fn add(&mut self, mut sym: Sym, name: &TokenReference, node: &impl Node) -> SymIx {
        (sym.line, sym.end_line) = lines(node);
        let src = &self.p.files[self.f].src;
        if let Some((a, b)) = node.range() {
            sym.start = a.bytes();
            let whole = closed(src, a.bytes(), b.bytes());
            sym.end_line = sym.line + whole.matches('\n').count();
        }
        let at = byte(name);
        let ix = self.p.add(sym);
        self.p.sym_at.insert((self.f, at), ix);
        ix
    }

    /// Walks the top-level statements.
    fn run(&mut self, ast: &Ast) {
        let block = ast.nodes();
        let returned = match block.last_stmt() {
            Some(LastStmt::Return(r)) => r.returns().iter().next(),
            _ => None,
        };
        let returned_name = returned.and_then(|e| match wrapped(e) {
            Expression::Var(Var::Name(n)) => Some(text(n)),
            _ => None,
        });
        let owners = owners(block.stmts(), returned_name.as_deref());

        if let Role::Script(kind) = self.p.files[self.f].role {
            let file = &self.p.files[self.f];
            let base = file.rel.rsplit('/').next().unwrap_or(&file.rel);
            let (mut name, _) = script_name(base);
            if name == "init" {
                name = file.rel.rsplit('/').nth(1).unwrap_or(name);
            }
            let word = format!("{kind} script");
            let mut sym = Sym::new(name, Shape::Function, "function", &word, self.f);
            sym.line = file.first_line;
            sym.end_line = file.src.lines().count().max(1);
            let ix = self.p.add(sym);
            self.p.files[self.f].body = Some(ix);
        }
        for stmt in block.stmts() {
            self.stmt(stmt, &owners);
        }
        if let Some(name) = returned_name {
            if let Some(&ix) = self.top.get(&name) {
                self.export(ix);
                self.p.files[self.f].returned = Some(ix);
            }
        } else if let Some(e) = returned {
            self.returned(e);
        }
    }

    /// Marks a symbol and its public members as exported.
    fn export(&mut self, ix: SymIx) {
        self.p.syms[ix].exported = true;
        let members: Vec<SymIx> = self.p.children[ix].values().copied().collect();
        for m in members {
            if !self.p.syms[m].name.starts_with('_') {
                self.export(m);
            }
        }
    }

    /// Exports what `return { new = Library.new }` names, and its owners.
    fn export_path(&mut self, path: &[&TokenReference]) {
        let Some(&(mut at)) = path.first().and_then(|n| self.top.get(&text(n))) else {
            return;
        };
        for n in &path[1..] {
            self.p.syms[at].exported = true;
            match self.p.children[at].get(&text(n)) {
                Some(&next) => at = next,
                None => return,
            }
        }
        self.export(at);
    }

    /// Declares a value that a module returns without a name: a table of
    /// data, or one function. It takes the module's name.
    fn returned(&mut self, e: &Expression) {
        let file = &self.p.files[self.f];
        let base = file.rel.rsplit('/').next().unwrap_or(&file.rel);
        let (mut name, _) = script_name(base);
        if name == "init" {
            name = file.rel.rsplit('/').nth(1).unwrap_or(name);
        }
        let name = name.to_string();
        let place = |sym: &mut Sym, n: &Expression| {
            (sym.line, sym.end_line) = lines(n);
            sym.start = n.start_position().map_or(0, |p| p.bytes());
        };
        let ix = match wrapped(e) {
            Expression::TableConstructor(t) => {
                // `return {}` closes a module that only holds types.
                if t.fields().is_empty() {
                    return;
                }
                let mut sym = Sym::new(&name, Shape::Table, "namespace", "returned table", self.f);
                place(&mut sym, e);
                let ix = self.p.add(sym);
                self.p.sym_at.insert((self.f, table_byte(t)), ix);
                self.members(ix, t);
                for field in t.fields().iter() {
                    if let Field::NameKey { value, .. } = field {
                        if let Expression::Var(v) = strip(value) {
                            self.export_path(&dotted(v).unwrap_or_default());
                        }
                    }
                }
                ix
            }
            Expression::Function(f) => {
                let mut sym = Sym::new(
                    &name,
                    Shape::Function,
                    "function",
                    "returned function",
                    self.f,
                );
                place(&mut sym, e);
                let ix = self.p.add(sym);
                self.p.sym_at.insert((self.f, byte(f.function_token())), ix);
                ix
            }
            _ => return,
        };
        self.export(ix);
        self.p.files[self.f].returned = Some(ix);
    }

    /// Declares what one top-level statement declares.
    fn stmt(&mut self, stmt: &Stmt, owners: &BTreeSet<String>) {
        match stmt {
            Stmt::LocalAssignment(a) => {
                let values: Vec<&Expression> = a.expressions().iter().collect();
                let types: Vec<_> = a.type_specifiers().collect();
                for (i, n) in a.names().iter().enumerate() {
                    let ty = types.get(i).copied().flatten();
                    self.local(n, values.get(i).copied(), ty, stmt, owners, false);
                }
            }
            Stmt::ConstAssignment(a) => {
                let values: Vec<&Expression> = a.expressions().iter().collect();
                let types: Vec<_> = a.type_specifiers().collect();
                for (i, n) in a.names().iter().enumerate() {
                    let ty = types.get(i).copied().flatten();
                    self.local(n, values.get(i).copied(), ty, stmt, owners, true);
                }
            }
            Stmt::LocalFunction(l) => {
                let mut sym = Sym::new(
                    &text(l.name()),
                    Shape::Function,
                    "function",
                    "local function",
                    self.f,
                );
                sym.annotations = attributes(l.attributes());
                self.top(l.name(), sym, stmt);
            }
            Stmt::ConstFunction(l) => {
                let mut sym = Sym::new(
                    &text(l.name()),
                    Shape::Function,
                    "function",
                    "const function",
                    self.f,
                );
                sym.annotations = attributes(l.attributes());
                self.top(l.name(), sym, stmt);
            }
            Stmt::FunctionDeclaration(d) => {
                let mut path: Vec<&TokenReference> = d.name().names().iter().collect();
                let method = d.name().method_name();
                path.extend(method);
                let anno = attributes(d.attributes());
                self.function(&path, method.is_some(), d.body(), anno, stmt);
            }
            Stmt::Assignment(a) => {
                let values: Vec<&Expression> = a.expressions().iter().collect();
                for (i, v) in a.variables().iter().enumerate() {
                    if let (Some(path), Some(e)) = (dotted(v), values.get(i)) {
                        self.assign(&path, e, stmt);
                    }
                }
            }
            Stmt::TypeDeclaration(t) => self.type_declaration(t, false, stmt),
            Stmt::ExportedTypeDeclaration(t) => {
                self.type_declaration(t.type_declaration(), true, stmt)
            }
            Stmt::TypeFunction(t) => self.type_function(t, false, stmt),
            Stmt::ExportedTypeFunction(t) => self.type_function(t.type_function(), true, stmt),
            _ => {}
        }
    }

    /// Adds a symbol at the top of the file.
    fn top(&mut self, name: &TokenReference, sym: Sym, node: &Stmt) -> SymIx {
        let ix = self.add(sym, name, node);
        self.top.insert(text(name), ix);
        self.declared.insert(text(name));
        ix
    }

    /// Declares one local of a `local` or `const` statement.
    fn local(
        &mut self,
        n: &TokenReference,
        value: Option<&Expression>,
        ty: Option<&TypeSpecifier>,
        node: &Stmt,
        owners: &BTreeSet<String>,
        constant: bool,
    ) {
        let name = text(n);
        if name == "_" {
            return;
        }
        if value.is_some_and(|e| reference(e, &self.known, &self.declared)) {
            self.known.insert(name.clone());
            self.declared.insert(name);
            return;
        }
        self.known.remove(&name);
        if let Some(Expression::Function(_)) = value.map(strip) {
            let sym = Sym::new(&name, Shape::Function, "function", "local function", self.f);
            self.top(n, sym, node);
            return;
        }
        let table = value.and_then(table_literal);
        let holds = table.is_some_and(|t| t.fields().iter().any(named));
        if let Some(t) = table {
            if ty.is_none() && (holds || owners.contains(&name)) {
                let sym = Sym::new(&name, Shape::Table, "namespace", "table", self.f);
                let ix = self.top(n, sym, node);
                self.members(ix, t);
                return;
            }
        }
        let (kind, word) = if constant || capitals(&name) {
            ("constant", "constant")
        } else {
            ("variable", "variable")
        };
        let mut sym = Sym::new(&name, Shape::Value, kind, word, self.f);
        if kind == "constant" {
            sym.value = value.map_or(String::new(), |e| self.short(e));
        }
        self.top(n, sym, node);
    }

    /// Returns an expression as written, cut to 80 characters.
    fn short(&self, e: &Expression) -> String {
        let s = source(&self.p.files[self.f].src, e);
        if s.chars().count() > 80 {
            s.chars().take(79).chain(['…']).collect()
        } else {
            s
        }
    }

    /// Declares the fields of a table literal as members.
    fn members(&mut self, owner: SymIx, t: &TableConstructor) {
        for field in t.fields().iter() {
            let (name, key, value) = match field {
                Field::NameKey { key, value, .. } => (text(key), key, value),
                Field::ExpressionKey {
                    key: Expression::String(k),
                    value,
                    ..
                } => (literal(k).unwrap_or_default(), k, value),
                _ => continue,
            };
            if name.is_empty() || name == "__index" {
                continue;
            }
            self.member(owner, &name, key, value, field);
        }
    }

    /// Declares one member with a value: a function, a table or a field.
    fn member(
        &mut self,
        owner: SymIx,
        name: &str,
        key: &TokenReference,
        value: &Expression,
        node: &impl Node,
    ) {
        let mut sym = match strip(value) {
            Expression::Function(_) => {
                Sym::new(name, Shape::Function, "function", "function", self.f)
            }
            _ => Sym::new(name, Shape::Value, "field", "field", self.f),
        };
        let literal = matches!(
            strip(value),
            Expression::Number(_)
                | Expression::String(_)
                | Expression::Symbol(_)
                | Expression::UnaryOperator { .. }
        );
        if literal {
            sym.value = self.short(value);
        }
        sym.parent = Some(owner);
        let inner = table_literal(value).filter(|t| t.fields().iter().any(named));
        if inner.is_some() {
            sym.shape = Shape::Table;
            sym.language_kind = "table field".into();
        }
        let ix = self.add(sym, key, node);
        if let Some(t) = inner {
            self.members(ix, t);
        }
    }

    /// Finds the table that all but the last name of a path stand for.
    fn owner(&self, path: &[&TokenReference]) -> Option<SymIx> {
        let mut at = *self.top.get(&text(path.first()?))?;
        for n in &path[1..path.len() - 1] {
            at = *self.p.children[at].get(&text(n))?;
        }
        (self.p.syms[at].shape == Shape::Table).then_some(at)
    }

    /// Declares `function X.f()`, `function X:f()` or `function f()`.
    fn function(
        &mut self,
        path: &[&TokenReference],
        colon: bool,
        body: &FunctionBody,
        annotations: Vec<String>,
        node: &Stmt,
    ) {
        let last = path[path.len() - 1];
        let name = text(last);
        if path.len() == 1 {
            let mut sym = Sym::new(
                &name,
                Shape::Function,
                "function",
                "global function",
                self.f,
            );
            sym.annotations = annotations;
            // The statement fills a local that the file declared before.
            sym.exported = !self.declared.contains(&name);
            self.top(last, sym, node);
            return;
        }
        let Some(owner) = self.owner(path) else {
            return;
        };
        let first = body.parameters().iter().next().map(|p| p.to_string());
        let takes_self = first.is_some_and(|p| p.trim() == "self");
        let class = self.p.syms[owner].class;
        let (kind, word) = if colon || takes_self {
            ("method", "method")
        } else if class && name == "new" {
            ("constructor", "constructor")
        } else {
            ("function", "function")
        };
        let mut sym = Sym::new(&name, Shape::Function, kind, word, self.f);
        sym.parent = Some(owner);
        sym.annotations = annotations;
        self.add(sym, last, node);
    }

    /// Declares `X.name = value` at the top of the file.
    fn assign(&mut self, path: &[&TokenReference], value: &Expression, node: &Stmt) {
        let last = path[path.len() - 1];
        if path.len() < 2 {
            return;
        }
        let Some(owner) = self.owner(path) else {
            return;
        };
        let name = text(last);
        if name == "__index" {
            let own = matches!(strip(value), Expression::Var(Var::Name(n))
                if self.top.get(&text(n)) == Some(&owner));
            if own {
                let s = &mut self.p.syms[owner];
                s.class = true;
                s.kind = "class";
                s.language_kind = "class".into();
            }
            return;
        }
        if !self.p.children[owner].contains_key(&name) {
            self.member(owner, &name, last, value, node);
        }
    }

    /// Declares a type and the fields of a table type.
    fn type_declaration(&mut self, t: &TypeDeclaration, exported: bool, node: &Stmt) {
        let name = text(t.type_name());
        let fields = match t.type_definition() {
            TypeInfo::Table { fields, .. } => Some(fields),
            _ => None,
        };
        let (kind, word) = if fields.is_some() {
            ("struct", "table type")
        } else {
            ("type_alias", "type alias")
        };
        let mut sym = Sym::new(&name, Shape::Type, kind, word, self.f);
        sym.exported = exported;
        sym.type_params = t
            .generics()
            .map(|g| source(&self.p.files[self.f].src, g))
            .unwrap_or_default();
        let ix = self.add(sym, t.type_name(), node);
        self.p.types[self.f].entry(name).or_insert(ix);
        for field in fields.into_iter().flat_map(|f| f.iter()) {
            self.type_field(ix, field, exported);
        }
    }

    /// Declares one field of a table type. A field that holds a function
    /// counts as a method, as in an interface.
    fn type_field(&mut self, owner: SymIx, field: &TypeField, exported: bool) {
        let TypeFieldKey::Name(key) = field.key() else {
            return;
        };
        let name = text(key);
        let mut sym = match field.value() {
            TypeInfo::Callback { .. } => {
                Sym::new(&name, Shape::Function, "method", "function field", self.f)
            }
            _ => Sym::new(&name, Shape::Value, "field", "field", self.f),
        };
        sym.parent = Some(owner);
        sym.exported = exported && !name.starts_with('_');
        if let Some(a) = field.access() {
            let word = if text(a) == "read" {
                "readonly"
            } else {
                "writeonly"
            };
            sym.modifiers.push(word.into());
        }
        self.add(sym, key, field);
    }

    /// Declares a `type function`.
    fn type_function(&mut self, t: &TypeFunction, exported: bool, node: &Stmt) {
        let name = text(t.function_name());
        let mut sym = Sym::new(&name, Shape::Type, "type_alias", "type function", self.f);
        sym.exported = exported;
        let ix = self.add(sym, t.function_name(), node);
        self.p.types[self.f].entry(name).or_insert(ix);
    }
}

/// Reports whether a field of a table literal has a name.
fn named(f: &Field) -> bool {
    matches!(
        f,
        Field::NameKey { .. }
            | Field::ExpressionKey {
                key: Expression::String(_),
                ..
            }
    )
}

/// Returns the byte of a table literal's opening brace.
pub fn table_byte(t: &TableConstructor) -> usize {
    byte(t.braces().tokens().0)
}

/// Lists the locals that later statements give members, and the one that the
/// module returns. An empty table with such a name declares a module or a
/// class; any other empty table holds data at run time.
fn owners<'a>(stmts: impl Iterator<Item = &'a Stmt>, returned: Option<&str>) -> BTreeSet<String> {
    let mut out: BTreeSet<String> = returned.map(String::from).into_iter().collect();
    for s in stmts {
        match s {
            Stmt::FunctionDeclaration(d) => {
                let names = d.name().names();
                if names.len() > 1 || d.name().method_name().is_some() {
                    out.extend(names.iter().next().map(text));
                }
            }
            Stmt::Assignment(a) => {
                for v in a.variables().iter() {
                    if let Some(path) = dotted(v).filter(|p| p.len() > 1) {
                        out.insert(text(path[0]));
                    }
                }
            }
            _ => {}
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_piece_gains_the_brackets_that_close_it() {
        let src = "type A = { [string]: Set<T>, } -- end";
        assert_eq!(closed(src, 9, 26), "{ [string]: Set<T>, }");
        assert_eq!(closed("(a) -> b, c", 0, 8), "(a) -> b");
        assert_eq!(one_line("f(\n\ta: { b },\n)"), "f(a: { b })");
    }
}
