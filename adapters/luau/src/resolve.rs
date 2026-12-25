//! The second pass: walks every function body, follows names to what they
//! stand for, and records the edges.
//!
//! Luau's own type checker offers no way to ask for this, so the resolver
//! follows the language's scope rules itself. It knows a value from a type
//! annotation, a `require`, a constructor call or `setmetatable`. It walks
//! the files until nothing new turns up, then once more to record. A name
//! that code writes twice keeps its value only when the writes agree.

use std::collections::{HashMap, HashSet};

use full_moon::ast::luau::{IndexedTypeInfo, TypeFieldKey, TypeInfo, TypeSpecifier};
use full_moon::ast::{
    Ast, Block, Call, Expression, Field, FunctionArgs, FunctionBody, Index, LastStmt, Parameter,
    Prefix, Stmt, Suffix, TableConstructor, Var,
};
use full_moon::node::Node;
use full_moon::tokenizer::TokenReference;

use crate::declare::{
    arguments, byte, chain, closed, lines, literal, source, string, strip, table_byte, text,
};
use crate::program::{Entrance, Program, Shape, Sym, SymIx, Val};
use crate::rojo::{find_module, join};
use crate::schema::{Param, Signature, TypeText};

/// The most passes that look for new facts before the one that records.
const MAX_PASSES: usize = 6;

/// Names a fact that the passes learn.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
enum Key {
    /// The value of a local, by its file and byte.
    Local(usize, usize),
    /// The value of a field, constant or variable.
    Field(SymIx),
    /// The first result of a function.
    Ret(SymIx),
    /// The first result of a function without a symbol.
    LocalRet(usize, usize),
    /// What a type stands for.
    Def(SymIx),
    /// What a module returns.
    Export(usize),
}

/// What a name in scope stands for.
#[derive(Debug, Clone, Default)]
struct Binding {
    /// The value, unless `key` holds it.
    val: Val,
    /// Where the value stands when code may write it.
    key: Option<Key>,
    /// The module that the name requires, for types such as `Types.Book`.
    module: Option<usize>,
    /// The name that a reader knows the value by: "Borrow" for
    /// `events:WaitForChild("Borrow")`.
    label: String,
}

/// Walks the code of one file at a time.
struct Walker<'a> {
    /// What the passes share.
    p: &'a mut Program,
    /// The entry-point plugins that run.
    plugins: &'a [String],
    /// The file, by index.
    f: usize,
    /// The names in scope, innermost last.
    scopes: Vec<HashMap<String, Binding>>,
    /// The generic names in scope.
    generics: Vec<String>,
    /// The function that the walk is in.
    cur: Option<SymIx>,
    /// The results of the function that the walk is in.
    returns: Val,
    /// The groups around a test, such as "Library".
    groups: Vec<String>,
    /// Whether this pass records edges.
    emit: bool,
    /// The facts of the last whole pass.
    prev: HashMap<Key, Val>,
    /// The facts of this pass.
    next: HashMap<Key, Val>,
    /// The names whose value an annotation gives.
    typed: HashSet<Key>,
    /// Whether the walk is in the value that the file returns.
    in_return: bool,
}

/// Resolves every file, and records edges, signatures, tests and entry
/// points in the program.
pub fn resolve(p: &mut Program, asts: &[Ast], plugins: &[String]) {
    let mut w = Walker {
        p,
        plugins,
        f: 0,
        scopes: Vec::new(),
        generics: Vec::new(),
        cur: None,
        returns: Val::Nil,
        groups: Vec::new(),
        emit: false,
        prev: HashMap::new(),
        next: HashMap::new(),
        typed: HashSet::new(),
        in_return: false,
    };
    for _ in 0..MAX_PASSES {
        w.pass(asts);
        let same = w.prev == w.next;
        w.prev = std::mem::take(&mut w.next);
        if same {
            break;
        }
    }
    w.emit = true;
    w.pass(asts);
}

impl Walker<'_> {
    /// Walks every file once.
    fn pass(&mut self, asts: &[Ast]) {
        for (f, ast) in asts.iter().enumerate() {
            self.f = f;
            self.scopes = vec![HashMap::new()];
            self.cur = self.p.files[f].body;
            self.returns = Val::Nil;
            self.groups.clear();
            self.types(ast.nodes());
            self.block(ast.nodes());
            let export = std::mem::take(&mut self.returns);
            self.set(Key::Export(f), export);
        }
    }

    /// Reads a fact: from the last whole pass, else from this one.
    fn get(&self, key: Key) -> Val {
        self.prev
            .get(&key)
            .or_else(|| self.next.get(&key))
            .cloned()
            .unwrap_or_default()
    }

    /// Records a fact that has one source, such as an annotation.
    fn set(&mut self, key: Key, val: Val) {
        self.next.insert(key, val.capped(4));
    }

    /// Records one write of a value that code may write more than once.
    fn write(&mut self, key: Key, val: Val) {
        let val = val.capped(4);
        let joined = match self.next.remove(&key) {
            Some(old) => old.join(val),
            None => val,
        };
        self.next.insert(key, joined);
    }

    /// Records an edge from the function that the walk is in.
    fn link(&mut self, to: SymIx, kind: &'static str, line: usize, exact: bool) {
        if let (true, Some(from)) = (self.emit, self.cur) {
            self.p.link(from, to, kind, line, exact);
        }
    }

    /// Records that a test, or a helper in a test file, uses a symbol.
    fn touch(&mut self, to: SymIx, line: usize) {
        if self.p.files[self.f].test {
            self.link(to, "uses", line, true);
        }
    }

    /// Puts a name in the innermost scope.
    fn bind(&mut self, name: String, b: Binding) {
        if let Some(s) = self.scopes.last_mut() {
            s.insert(name, b);
        }
    }

    /// Finds a name in the scopes.
    fn find(&self, name: &str) -> Option<&Binding> {
        self.scopes.iter().rev().find_map(|s| s.get(name))
    }

    /// Returns the value of a binding.
    fn value(&self, b: &Binding) -> Val {
        b.key.map_or_else(|| b.val.clone(), |k| self.get(k))
    }

    // ---- Types ----------------------------------------------------------

    /// Reads the meaning of every type that a file declares. Types may refer
    /// to types below them, so this runs before the statements; `require`
    /// names come from the last pass.
    fn types(&mut self, block: &Block) {
        // Types such as `Types.Book` need the modules that names require.
        for s in block.stmts() {
            let (names, values) = match s {
                Stmt::LocalAssignment(a) => (a.names(), a.expressions()),
                Stmt::ConstAssignment(a) => (a.names(), a.expressions()),
                _ => continue,
            };
            {
                for (n, e) in names.iter().zip(values.iter()) {
                    let emit = std::mem::replace(&mut self.emit, false);
                    let simple =
                        matches!(strip(e), Expression::FunctionCall(_) | Expression::Var(_));
                    let val = match self.p.sym_at.get(&(self.f, byte(n))) {
                        Some(&ix) if self.p.syms[ix].shape == Shape::Table => Val::Table(ix),
                        _ if simple => self.expr(e),
                        _ => Val::Unknown,
                    };
                    let module = self.required(e);
                    self.emit = emit;
                    let b = Binding {
                        val,
                        module,
                        label: text(n),
                        ..Binding::default()
                    };
                    self.bind(text(n), b);
                }
            }
        }
        for s in block.stmts() {
            let t = match s {
                Stmt::TypeDeclaration(t) => t,
                Stmt::ExportedTypeDeclaration(t) => t.type_declaration(),
                _ => continue,
            };
            let Some(&ix) = self.p.sym_at.get(&(self.f, byte(t.type_name()))) else {
                continue;
            };
            let depth = self.generics.len();
            self.push_generics(t.generics());
            let info = t.type_definition();
            let def = self.ty(info);
            self.set(Key::Def(ix), def);
            if let TypeInfo::Table { fields, .. } = info {
                for field in fields.iter() {
                    if let TypeFieldKey::Name(k) = field.key() {
                        if let Some(&m) = self.p.sym_at.get(&(self.f, byte(k))) {
                            self.type_field(m, field.value());
                        }
                    }
                }
            } else if self.emit {
                let text = self.type_text(info);
                self.p.syms[ix].type_text = Some(text);
                self.embeds(ix, info);
            }
            self.generics.truncate(depth);
        }
    }

    /// Records what a type alias builds on: each part of `A & B`, and the
    /// data and the class of `typeof(setmetatable({} :: Data, Class))`.
    fn embeds(&mut self, ix: SymIx, info: &TypeInfo) {
        if matches!(info, TypeInfo::Intersection(_) | TypeInfo::Typeof { .. }) {
            let line = lines(info).0;
            for r in self.refs(info) {
                self.p.link(ix, r, "extends", line, true);
            }
        }
    }

    /// Reads the type of one field of a table type.
    fn type_field(&mut self, m: SymIx, info: &TypeInfo) {
        let line = lines(info).0;
        if let TypeInfo::Callback {
            generics,
            arguments,
            return_type,
            ..
        } = info
        {
            let depth = self.generics.len();
            self.push_generics(generics.as_ref());
            let ret = self.ty(return_type);
            self.set(Key::Ret(m), ret);
            if self.emit {
                let mut params = Vec::new();
                for a in arguments.iter() {
                    let name = a.name().map_or(String::new(), |(n, _)| text(n));
                    if name != "self" {
                        params.push(self.param(&name, Some(a.type_info())));
                    }
                }
                let results = self.results(return_type);
                let src = &self.p.files[self.f].src;
                let signature = Signature {
                    type_params: generics.as_ref().map_or(String::new(), |g| source(src, g)),
                    params,
                    results,
                    text: format!("{}: {}", self.p.syms[m].name, source(src, info)),
                };
                self.signature_links(m, &signature, line);
                self.p.syms[m].signature = Some(signature);
            }
            self.generics.truncate(depth);
            return;
        }
        let val = self.ty(info);
        self.set(Key::Field(m), val);
        if self.emit {
            let text = self.type_text(info);
            for r in self.refs(info) {
                self.p.link(m, r, "field_type", line, true);
            }
            self.p.syms[m].type_text = Some(text);
        }
    }

    /// Puts generic names in scope.
    fn push_generics(&mut self, g: Option<&full_moon::ast::luau::GenericDeclaration>) {
        use full_moon::ast::luau::GenericParameterInfo as G;
        for p in g.into_iter().flat_map(|g| g.generics().iter()) {
            self.generics.push(match p.parameter() {
                G::Name(n) => text(n),
                G::Variadic { name, .. } => text(name),
                _ => continue,
            });
        }
    }

    /// Finds the symbol that a type's name stands for.
    fn type_symbol(&self, module: Option<&str>, name: &str) -> Option<SymIx> {
        if module.is_none() && self.generics.iter().any(|g| g == name) {
            return None;
        }
        let file = match module {
            Some(m) => self.find(m)?.module?,
            None => self.f,
        };
        self.p.types[file].get(name).copied()
    }

    /// Returns the value that a type describes.
    fn ty(&mut self, info: &TypeInfo) -> Val {
        match info {
            TypeInfo::Basic(n) | TypeInfo::Generic { base: n, .. } => {
                let name = text(n);
                match name.as_str() {
                    "nil" => return Val::Nil,
                    "any" | "unknown" | "never" => return Val::Unknown,
                    "string" | "number" | "boolean" | "buffer" => return Val::Prim,
                    _ => {}
                }
                if self.generics.contains(&name) {
                    return Val::Unknown;
                }
                match self.type_symbol(None, &name) {
                    Some(ix) => Val::Inst(ix),
                    None => Val::Outside(name),
                }
            }
            TypeInfo::Module {
                module, type_info, ..
            } => {
                let name = match &**type_info {
                    IndexedTypeInfo::Basic(n) => text(n),
                    IndexedTypeInfo::Generic { base, .. } => text(base),
                    _ => return Val::Unknown,
                };
                match self.type_symbol(Some(&text(module)), &name) {
                    Some(ix) => Val::Inst(ix),
                    None => Val::Outside(name),
                }
            }
            TypeInfo::String(_) | TypeInfo::Boolean(_) => Val::Prim,
            TypeInfo::Array { type_info, .. } => {
                Val::Map(Box::new(Val::Prim), Box::new(self.ty(type_info)))
            }
            TypeInfo::Optional { base, .. } => self.ty(base),
            TypeInfo::Tuple { types, .. } => match types.iter().next() {
                Some(t) => self.ty(t),
                None => Val::Nil,
            },
            TypeInfo::Callback {
                generics,
                return_type,
                ..
            } => {
                let depth = self.generics.len();
                self.push_generics(generics.as_ref());
                let ret = self.ty(return_type);
                self.generics.truncate(depth);
                Val::Callable(Box::new(ret))
            }
            TypeInfo::Union(u) => {
                let parts: Vec<Val> = u.types().iter().map(|t| self.ty(t)).collect();
                parts.into_iter().fold(Val::Nil, Val::join)
            }
            TypeInfo::Intersection(u) => {
                let mut parts: Vec<Val> = u.types().iter().map(|t| self.ty(t)).collect();
                parts.retain(|v| *v != Val::Unknown);
                match parts.len() {
                    1 => parts.remove(0),
                    _ => Val::All(parts),
                }
            }
            TypeInfo::Table { fields, .. } => {
                let mut record = std::collections::BTreeMap::new();
                for field in fields.iter() {
                    match field.key() {
                        TypeFieldKey::Name(k) => {
                            let v = self.ty(field.value());
                            record.insert(text(k), v);
                        }
                        TypeFieldKey::IndexSignature { inner, .. } if fields.len() == 1 => {
                            let k = self.ty(inner);
                            let v = self.ty(field.value());
                            return Val::Map(Box::new(k), Box::new(v));
                        }
                        _ => {}
                    }
                }
                Val::Record(record)
            }
            TypeInfo::Typeof { inner, .. } => {
                let emit = std::mem::replace(&mut self.emit, false);
                let v = self.expr(inner);
                self.emit = emit;
                v
            }
            _ => Val::Unknown,
        }
    }

    /// Lists the symbols that a type names, in the order that it names them.
    fn refs(&mut self, info: &TypeInfo) -> Vec<SymIx> {
        let mut out = Vec::new();
        self.collect_refs(info, &mut out);
        let mut seen = HashSet::new();
        out.retain(|r| seen.insert(*r));
        out
    }

    /// Adds the symbols that a type names to a list.
    fn collect_refs(&mut self, info: &TypeInfo, out: &mut Vec<SymIx>) {
        match info {
            TypeInfo::Basic(n) => out.extend(self.type_symbol(None, &text(n))),
            TypeInfo::Generic { base, generics, .. } => {
                out.extend(self.type_symbol(None, &text(base)));
                generics.iter().for_each(|g| self.collect_refs(g, out));
            }
            TypeInfo::Module {
                module, type_info, ..
            } => match &**type_info {
                IndexedTypeInfo::Basic(n) => {
                    out.extend(self.type_symbol(Some(&text(module)), &text(n)));
                }
                IndexedTypeInfo::Generic { base, generics, .. } => {
                    out.extend(self.type_symbol(Some(&text(module)), &text(base)));
                    generics.iter().for_each(|g| self.collect_refs(g, out));
                }
                _ => {}
            },
            TypeInfo::Array { type_info, .. } | TypeInfo::Variadic { type_info, .. } => {
                self.collect_refs(type_info, out);
            }
            TypeInfo::Optional { base, .. } => self.collect_refs(base, out),
            TypeInfo::Tuple { types, .. } => types.iter().for_each(|t| self.collect_refs(t, out)),
            TypeInfo::Callback {
                generics,
                arguments,
                return_type,
                ..
            } => {
                let depth = self.generics.len();
                self.push_generics(generics.as_ref());
                arguments
                    .iter()
                    .for_each(|a| self.collect_refs(a.type_info(), out));
                self.collect_refs(return_type, out);
                self.generics.truncate(depth);
            }
            TypeInfo::Union(u) => u.types().iter().for_each(|t| self.collect_refs(t, out)),
            TypeInfo::Intersection(u) => u.types().iter().for_each(|t| self.collect_refs(t, out)),
            TypeInfo::Table { fields, .. } => {
                for field in fields.iter() {
                    if let TypeFieldKey::IndexSignature { inner, .. } = field.key() {
                        self.collect_refs(inner, out);
                    }
                    self.collect_refs(field.value(), out);
                }
            }
            TypeInfo::Typeof { .. } => {
                let mut v = self.ty(info);
                loop {
                    match v {
                        Val::Inst(ix) | Val::Table(ix) => out.push(ix),
                        Val::Meta(data, class) => {
                            out.push(class);
                            v = *data;
                            continue;
                        }
                        _ => {}
                    }
                    break;
                }
            }
            _ => {}
        }
    }

    /// Writes a type as a reader sees it, with the symbols it names. The
    /// links hold symbol numbers here; `extract.rs` turns them into IDs.
    fn type_text(&mut self, info: &TypeInfo) -> TypeText {
        TypeText {
            text: source(&self.p.files[self.f].src, info),
            refs: self.refs(info).iter().map(ToString::to_string).collect(),
        }
    }

    /// Describes one parameter.
    fn param(&mut self, name: &str, info: Option<&TypeInfo>) -> Param {
        let t = info.map(|i| self.type_text(i));
        let (type_text, refs) = t.map_or_else(Default::default, |t| (t.text, t.refs));
        Param {
            name: name.to_string(),
            type_text,
            refs,
            rest: name == "...",
        }
    }

    /// Describes the results that a return type names.
    fn results(&mut self, info: &TypeInfo) -> Vec<Param> {
        match info {
            TypeInfo::Tuple { types, .. } => {
                types.iter().map(|t| self.param("", Some(t))).collect()
            }
            _ => vec![self.param("", Some(info))],
        }
    }

    /// Records the types that a signature names.
    fn signature_links(&mut self, ix: SymIx, s: &Signature, line: usize) {
        for (list, kind) in [(&s.params, "param_type"), (&s.results, "return_type")] {
            for r in list.iter().flat_map(|p| &p.refs) {
                if let Ok(to) = r.parse() {
                    self.p.link(ix, to, kind, line, true);
                }
            }
        }
    }

    // ---- Statements -----------------------------------------------------

    /// Walks a block in a scope of its own.
    fn scoped(&mut self, b: &Block) {
        self.scopes.push(HashMap::new());
        self.block(b);
        self.scopes.pop();
    }

    /// Walks the statements of a block.
    fn block(&mut self, b: &Block) {
        for s in b.stmts() {
            self.stmt(s);
        }
        if let Some(LastStmt::Return(r)) = b.last_stmt() {
            let mut first = Val::Nil;
            for (i, e) in r.returns().iter().enumerate() {
                self.in_return = self.scopes.len() == 1;
                let v = self.expr(e);
                self.in_return = false;
                if i == 0 {
                    first = v;
                }
            }
            let old = std::mem::take(&mut self.returns);
            self.returns = old.join(first);
        }
    }

    /// Walks one statement.
    fn stmt(&mut self, s: &Stmt) {
        match s {
            Stmt::LocalAssignment(a) => {
                let names: Vec<_> = a.names().iter().collect();
                let types: Vec<_> = a.type_specifiers().collect();
                let values: Vec<_> = a.expressions().iter().collect();
                self.locals(&names, &types, &values);
            }
            Stmt::ConstAssignment(a) => {
                let names: Vec<_> = a.names().iter().collect();
                let types: Vec<_> = a.type_specifiers().collect();
                let values: Vec<_> = a.expressions().iter().collect();
                self.locals(&names, &types, &values);
            }
            Stmt::LocalFunction(l) => self.local_function(l.name(), l.body(), s),
            Stmt::ConstFunction(l) => self.local_function(l.name(), l.body(), s),
            Stmt::FunctionDeclaration(d) => {
                let names: Vec<_> = d.name().names().iter().collect();
                let last = d.name().method_name().unwrap_or(names[names.len() - 1]);
                let sym = self.p.sym_at.get(&(self.f, byte(last))).copied();
                if let (Some(ix), 1, None) = (sym, names.len(), d.name().method_name()) {
                    let b = Binding {
                        val: Val::Func(ix),
                        label: text(last),
                        ..Binding::default()
                    };
                    self.bind(text(last), b);
                }
                let this = sym.and_then(|ix| self.this(ix));
                let this = if d.name().method_name().is_some() {
                    Some(this.unwrap_or_default())
                } else {
                    None
                };
                self.function(
                    d.body(),
                    sym,
                    this,
                    &head(&self.p.files[self.f].src, s, d.body()),
                );
            }
            Stmt::Assignment(a) => {
                let values: Vec<&Expression> = a.expressions().iter().collect();
                for (i, v) in a.variables().iter().enumerate() {
                    self.assign(v, values.get(i).copied());
                }
                for e in values.iter().skip(a.variables().len()) {
                    self.expr(e);
                }
            }
            Stmt::CompoundAssignment(a) => {
                self.var(a.lhs());
                self.expr(a.rhs());
            }
            Stmt::FunctionCall(c) => {
                let steps: Vec<_> = c.suffixes().collect();
                self.steps(c.prefix(), &steps);
            }
            Stmt::Do(d) => self.scoped(d.block()),
            Stmt::If(i) => {
                self.expr(i.condition());
                self.scoped(i.block());
                for e in i.else_if().into_iter().flatten() {
                    self.expr(e.condition());
                    self.scoped(e.block());
                }
                if let Some(b) = i.else_block() {
                    self.scoped(b);
                }
            }
            Stmt::While(w) => {
                self.expr(w.condition());
                self.scoped(w.block());
            }
            Stmt::Repeat(r) => {
                self.scopes.push(HashMap::new());
                self.block(r.block());
                self.expr(r.until());
                self.scopes.pop();
            }
            Stmt::NumericFor(n) => {
                self.expr(n.start());
                self.expr(n.end());
                if let Some(e) = n.step() {
                    self.expr(e);
                }
                self.scopes.push(HashMap::new());
                self.local(n.index_variable(), None, Val::Prim, None, None);
                self.block(n.block());
                self.scopes.pop();
            }
            Stmt::GenericFor(g) => {
                let vals: Vec<Val> = g.expressions().iter().map(|e| self.expr(e)).collect();
                let over = vals.into_iter().next().unwrap_or_default();
                let (k, v) = match self.shape(over) {
                    Val::Map(k, v) => (*k, *v),
                    _ => (Val::Unknown, Val::Unknown),
                };
                self.scopes.push(HashMap::new());
                let types: Vec<_> = g.type_specifiers().collect();
                for (i, n) in g.names().iter().enumerate() {
                    let val = match i {
                        0 => k.clone(),
                        1 => v.clone(),
                        _ => Val::Unknown,
                    };
                    self.local(n, types.get(i).copied().flatten(), val, None, None);
                }
                self.block(g.block());
                self.scopes.pop();
            }
            _ => {}
        }
    }

    /// Walks a `local` or `const` statement.
    fn locals(
        &mut self,
        names: &[&TokenReference],
        types: &[Option<&TypeSpecifier>],
        values: &[&Expression],
    ) {
        let mut vals = Vec::new();
        for (i, e) in values.iter().enumerate() {
            let sym = names
                .get(i)
                .and_then(|n| self.p.sym_at.get(&(self.f, byte(n))).copied());
            vals.push(self.assigned(e, sym));
        }
        for (i, n) in names.iter().enumerate() {
            let val = match vals.get(i) {
                Some(v) => v.clone(),
                None if values.is_empty() => Val::Nil,
                None => Val::Unknown,
            };
            let value = values.get(i).copied();
            let module = value.and_then(|e| self.required(e));
            let label = value.and_then(|e| self.label(e));
            self.local(n, types.get(i).copied().flatten(), val, module, label);
        }
    }

    /// Walks a value that code gives to a declared name. A function takes
    /// the name's symbol.
    fn assigned(&mut self, e: &Expression, sym: Option<SymIx>) -> Val {
        if let (Expression::Function(f), Some(ix)) = (strip(e), sym) {
            let head = format!(
                "{}{}",
                self.p.local_path(ix),
                head(&self.p.files[self.f].src, &**f, f.body()).trim_start_matches("function")
            );
            self.function(f.body(), Some(ix), None, &format!("function {head}"));
            return Val::Func(ix);
        }
        let v = self.expr(e);
        if let Some(ix) = sym.filter(|&ix| self.p.syms[ix].shape == Shape::Table) {
            // `local Sub = setmetatable({}, Base)` makes a subclass.
            if let Val::Meta(_, base) = v {
                self.base(ix, base, lines(e).0);
            }
            return Val::Table(ix);
        }
        v
    }

    /// Records that one class builds on another.
    fn base(&mut self, ix: SymIx, base: SymIx, line: usize) {
        if ix != base {
            self.p.bases.insert(ix, base);
            if self.emit {
                self.p.link(ix, base, "extends", line, true);
            }
        }
    }

    /// Puts one local in scope.
    fn local(
        &mut self,
        n: &TokenReference,
        ty: Option<&TypeSpecifier>,
        val: Val,
        module: Option<usize>,
        label: Option<String>,
    ) {
        let name = text(n);
        let mut b = Binding {
            module,
            label: label.unwrap_or_else(|| name.clone()),
            ..Binding::default()
        };
        let sym = self.p.sym_at.get(&(self.f, byte(n))).copied();
        match sym.map(|ix| (ix, self.p.syms[ix].shape)) {
            Some((ix, Shape::Table)) => b.val = Val::Table(ix),
            Some((ix, Shape::Function)) => b.val = Val::Func(ix),
            _ => {
                let key = sym.map_or(Key::Local(self.f, byte(n)), Key::Field);
                b.key = Some(key);
                match ty.map(TypeSpecifier::type_info) {
                    Some(info) => {
                        let v = self.ty(info);
                        // An annotation such as `any` hides a value that the
                        // code shows.
                        if v == Val::Unknown {
                            self.write(key, val);
                        } else {
                            self.typed.insert(key);
                            self.set(key, v);
                        }
                        if let (true, Some(ix)) = (self.emit, sym) {
                            let text = self.type_text(info);
                            self.p.syms[ix].type_text = Some(text);
                        }
                    }
                    None => self.write(key, val),
                }
            }
        }
        self.bind(name, b);
    }

    /// Walks a local function.
    fn local_function(&mut self, n: &TokenReference, body: &FunctionBody, node: &Stmt) {
        let sym = self.p.sym_at.get(&(self.f, byte(n))).copied();
        let ret = Key::LocalRet(self.f, byte(n));
        let val = match sym {
            Some(ix) => Val::Func(ix),
            None => Val::Callable(Box::new(self.get(ret))),
        };
        let b = Binding {
            val,
            label: text(n),
            ..Binding::default()
        };
        self.bind(text(n), b);
        let r = self.function(
            body,
            sym,
            None,
            &head(&self.p.files[self.f].src, node, body),
        );
        if sym.is_none() {
            self.set(ret, r);
        }
    }

    /// Returns what `self` stands for in a member function.
    fn this(&self, ix: SymIx) -> Option<Val> {
        let owner = self.p.syms[ix].parent?;
        let s = &self.p.syms[owner];
        if s.shape != Shape::Table {
            return None;
        }
        Some(if s.class {
            Val::Meta(Box::new(Val::Unknown), owner)
        } else {
            Val::Table(owner)
        })
    }

    /// Walks a function's body and returns its first result. `this` gives
    /// the implicit `self` of `function X:f()`.
    fn function(
        &mut self,
        body: &FunctionBody,
        sym: Option<SymIx>,
        this: Option<Val>,
        head: &str,
    ) -> Val {
        self.scopes.push(HashMap::new());
        let depth = self.generics.len();
        self.push_generics(body.generics());
        let cur = self.cur;
        if sym.is_some() {
            self.cur = sym;
        }
        let returns = std::mem::replace(&mut self.returns, Val::Nil);
        if let Some(v) = this {
            let b = Binding {
                val: v,
                label: "self".into(),
                ..Binding::default()
            };
            self.bind("self".into(), b);
        }
        let types: Vec<_> = body.type_specifiers().collect();
        let mut params = Vec::new();
        for (i, p) in body.parameters().iter().enumerate() {
            let ty = types.get(i).copied().flatten();
            let name = match p {
                Parameter::Name(n) => {
                    let implied = if i == 0 && text(n) == "self" {
                        sym.and_then(|ix| self.this(ix)).unwrap_or_default()
                    } else {
                        Val::Unknown
                    };
                    // A caller may pass anything, so only an annotation or
                    // the name `self` tells the value.
                    self.local(n, ty, implied, None, None);
                    text(n)
                }
                _ => "...".to_string(),
            };
            if self.emit && sym.is_some() && !(i == 0 && name == "self") {
                params.push(self.param(&name, ty.map(TypeSpecifier::type_info)));
            }
        }
        self.block(body.block());
        let inferred = std::mem::replace(&mut self.returns, returns);
        let ret = match body.return_type() {
            Some(t) => match self.ty(t.type_info()) {
                Val::Unknown => inferred,
                v => v,
            },
            None => inferred,
        };
        if let Some(ix) = sym {
            self.set(Key::Ret(ix), ret.clone());
            if self.emit {
                let results = body
                    .return_type()
                    .map_or(Vec::new(), |t| self.results(t.type_info()));
                let src = &self.p.files[self.f].src;
                let signature = Signature {
                    type_params: body.generics().map_or(String::new(), |g| source(src, g)),
                    params,
                    results,
                    text: head.to_string(),
                };
                let line = self.p.syms[ix].line;
                self.signature_links(ix, &signature, line);
                self.p.syms[ix].signature = Some(signature);
            }
        }
        self.cur = cur;
        self.generics.truncate(depth);
        self.scopes.pop();
        ret
    }

    /// Walks one assignment.
    fn assign(&mut self, v: &Var, value: Option<&Expression>) {
        match v {
            Var::Name(n) => {
                let sym = self.p.sym_at.get(&(self.f, byte(n))).copied();
                let val = value.map_or(Val::Nil, |e| self.assigned(e, sym));
                if let Some(k) = self.find(&text(n)).and_then(|b| b.key) {
                    self.write_typed(k, val);
                }
            }
            Var::Expression(x) => {
                let steps: Vec<&Suffix> = x.suffixes().collect();
                let Some((last, init)) = steps.split_last() else {
                    return;
                };
                let (owner, trail) = self.steps(x.prefix(), init);
                let Suffix::Index(Index::Dot { name, .. }) = last else {
                    if let Suffix::Index(Index::Brackets { expression, .. }) = last {
                        self.expr(expression);
                    }
                    if let Some(e) = value {
                        self.expr(e);
                    }
                    return;
                };
                let sym = self.p.sym_at.get(&(self.f, byte(name))).copied();
                let val = value.map_or(Val::Nil, |e| self.assigned(e, sym));
                let name_text = text(name);
                if let (Some(e), "OnServerInvoke" | "OnClientInvoke" | "OnInvoke") =
                    (value, name_text.as_str())
                {
                    let line = lines(name).0;
                    self.entrance(
                        "roblox-remote",
                        "message",
                        &trail,
                        &name_text,
                        e,
                        &val,
                        line,
                    );
                }
                if name_text != "__index" {
                    self.write_member(&owner, name, val, sym);
                }
            }
            _ => {}
        }
    }

    /// Records a write to a name, unless an annotation gives its value.
    fn write_typed(&mut self, key: Key, val: Val) {
        if !self.typed.contains(&key) {
            self.write(key, val);
        }
    }

    /// Records a write to a member. A write through `self` to a new name
    /// declares a field of the class, when the class sits in the same file.
    fn write_member(&mut self, owner: &Val, name: &TokenReference, val: Val, sym: Option<SymIx>) {
        let n = text(name);
        if let Some(ix) = sym {
            if self.p.syms[ix].shape == Shape::Value {
                self.write(Key::Field(ix), val);
            }
            return;
        }
        if let Some((_, found)) = self.member(owner, &n, 0) {
            if let Some(ix) = found {
                self.touch(ix, lines(name).0);
                let own = self.p.syms[ix].parent.map(|p| self.p.syms[p].shape);
                if self.p.syms[ix].shape == Shape::Value && own == Some(Shape::Table) {
                    self.write(Key::Field(ix), val);
                }
            }
            return;
        }
        let (class, word) = match owner {
            Val::Meta(d, c) if **d == Val::Unknown => (*c, "instance field"),
            Val::Table(t) => (*t, "field"),
            _ => return,
        };
        if self.p.syms[class].file != self.f || self.p.syms[class].shape != Shape::Table {
            return;
        }
        let mut s = Sym::new(&n, Shape::Value, "field", word, self.f);
        s.parent = Some(class);
        (s.line, s.end_line) = lines(name);
        s.start = byte(name);
        s.exported = self.p.syms[class].exported && !n.starts_with('_');
        let ix = self.p.add(s);
        self.write(Key::Field(ix), val);
    }

    // ---- Expressions ----------------------------------------------------

    /// Walks an expression and returns what is known about its value.
    fn expr(&mut self, e: &Expression) -> Val {
        match e {
            Expression::BinaryOperator { lhs, binop, rhs } => {
                let l = self.expr(lhs);
                let r = self.expr(rhs);
                match binop.to_string().trim() {
                    "and" => r,
                    // `x or fallback`: the first side tells the shape.
                    "or" if matches!(l, Val::Nil | Val::Unknown) => Val::Unknown,
                    "or" => l,
                    _ => Val::Prim,
                }
            }
            Expression::Parentheses { expression, .. } => self.expr(expression),
            Expression::UnaryOperator { expression, .. } => {
                self.expr(expression);
                Val::Prim
            }
            Expression::Function(f) => {
                if let Some(&ix) = self.p.sym_at.get(&(self.f, byte(f.function_token()))) {
                    let h = head(&self.p.files[self.f].src, &**f, f.body());
                    self.function(f.body(), Some(ix), None, &h);
                    return Val::Func(ix);
                }
                Val::Callable(Box::new(self.function(f.body(), None, None, "")))
            }
            Expression::FunctionCall(c) => {
                let steps: Vec<_> = c.suffixes().collect();
                self.steps(c.prefix(), &steps).0
            }
            Expression::IfExpression(i) => {
                self.expr(i.condition());
                let mut v = self.expr(i.if_expression());
                for x in i.else_if_expressions().into_iter().flatten() {
                    self.expr(x.condition());
                    let w = self.expr(x.expression());
                    v = v.join(w);
                }
                let w = self.expr(i.else_expression());
                v.join(w)
            }
            Expression::InterpolatedString(s) => {
                for x in s.expressions() {
                    self.expr(x);
                }
                Val::Prim
            }
            Expression::TableConstructor(t) => self.table(t),
            Expression::Number(_) | Expression::String(_) => Val::Prim,
            Expression::Symbol(t) => match text(t).as_str() {
                "nil" => Val::Nil,
                "true" | "false" => Val::Prim,
                _ => Val::Unknown,
            },
            Expression::TypeAssertion {
                expression,
                type_assertion,
            } => {
                let v = self.expr(expression);
                match self.ty(type_assertion.cast_to()) {
                    Val::Unknown => v,
                    cast => cast,
                }
            }
            Expression::Var(v) => self.var(v),
            _ => Val::Unknown,
        }
    }

    /// Reads a name or a path such as `a.b.c`.
    fn var(&mut self, v: &Var) -> Val {
        match v {
            Var::Name(n) => self.name(n),
            Var::Expression(x) => {
                let steps: Vec<_> = x.suffixes().collect();
                self.steps(x.prefix(), &steps).0
            }
            _ => Val::Unknown,
        }
    }

    /// Reads a table literal: a declared table, a list or a set of fields.
    fn table(&mut self, t: &TableConstructor) -> Val {
        let mut record = std::collections::BTreeMap::new();
        let mut items = Val::Nil;
        let (mut listed, mut keyed) = (false, false);
        for field in t.fields().iter() {
            let (key, value) = match field {
                Field::NameKey { key, value, .. } => (Some((key, text(key))), value),
                Field::ExpressionKey { key, value, .. } => {
                    self.expr(key);
                    match key {
                        Expression::String(k) => (Some((k, literal(k).unwrap_or_default())), value),
                        _ => (None, value),
                    }
                }
                Field::NoKey(value) => {
                    listed = true;
                    let v = self.expr(value);
                    items = items.join(v);
                    continue;
                }
                _ => continue,
            };
            let Some((token, name)) = key else {
                let v = self.expr(value);
                items = items.join(v);
                keyed = true;
                continue;
            };
            let sym = self.p.sym_at.get(&(self.f, byte(token))).copied();
            if self.p.files[self.f].test && self.in_return && self.scopes.len() == 1 {
                if let Expression::Function(f) = strip(value) {
                    let line = lines(token).0;
                    self.test(byte(token), line, &name, f.body());
                    continue;
                }
            }
            let v = self.assigned(value, sym);
            if let Some(ix) = sym.filter(|&ix| self.p.syms[ix].shape == Shape::Value) {
                self.write(Key::Field(ix), v.clone());
            }
            record.insert(name, v);
        }
        if let Some(&ix) = self.p.sym_at.get(&(self.f, table_byte(t))) {
            return Val::Table(ix);
        }
        if (listed || keyed) && record.is_empty() {
            let key = if listed { Val::Prim } else { Val::Unknown };
            return Val::Map(Box::new(key), Box::new(items));
        }
        Val::Record(record)
    }

    /// Reads one name.
    fn name(&mut self, n: &TokenReference) -> Val {
        let name = text(n);
        if let Some(b) = self.find(&name) {
            let v = self.value(b);
            if let Val::Func(ix) = v {
                self.touch(ix, lines(n).0);
            }
            return v;
        }
        match name.as_str() {
            "script" => self
                .p
                .tree
                .of_file
                .get(&self.f)
                .map_or(Val::Unknown, |&n| Val::Node(n)),
            "game" => Val::Node(0),
            "workspace" => self.child(0, "Workspace"),
            _ => Val::Outside(name),
        }
    }

    /// Finds an instance below another. An instance that the project does
    /// not describe counts as outside.
    fn child(&self, node: usize, name: &str) -> Val {
        let n = &self.p.tree.nodes[node];
        match n.children.get(name) {
            Some(&c) => Val::Node(c),
            None if name == "Parent" && n.parent != node => Val::Node(n.parent),
            None => Val::Outside(name.to_string()),
        }
    }

    /// Follows a type to the shape that it stands for.
    fn shape(&self, mut v: Val) -> Val {
        for _ in 0..8 {
            match v {
                Val::Inst(ix) => v = self.get(Key::Def(ix)),
                _ => break,
            }
        }
        v
    }

    /// Finds a member of a value: what it holds, and its symbol.
    fn member(&self, v: &Val, name: &str, depth: usize) -> Option<(Val, Option<SymIx>)> {
        if depth > 8 {
            return None;
        }
        match v {
            Val::Table(t) => match self.p.children[*t].get(name) {
                Some(&ix) => Some((self.symbol(ix), Some(ix))),
                None => {
                    let base = *self.p.bases.get(t)?;
                    self.member(&Val::Table(base), name, depth + 1)
                }
            },
            Val::Inst(t) => match self.p.children[*t].get(name) {
                Some(&ix) => Some((self.symbol(ix), Some(ix))),
                None => self.member(&self.get(Key::Def(*t)), name, depth + 1),
            },
            Val::Meta(data, class) => self
                .member(data, name, depth + 1)
                .or_else(|| self.member(&Val::Table(*class), name, depth + 1)),
            Val::All(parts) => parts.iter().find_map(|p| self.member(p, name, depth + 1)),
            Val::Record(m) => m.get(name).map(|v| (v.clone(), None)),
            Val::Node(n) => Some((self.child(*n, name), None)),
            Val::Outside(o) if o.is_empty() => Some((v.clone(), None)),
            Val::Outside(o) => Some((Val::Outside(format!("{o}.{name}")), None)),
            Val::Prim => Some((Val::Outside(String::new()), None)),
            _ => None,
        }
    }

    /// Returns the value that a symbol holds.
    fn symbol(&self, ix: SymIx) -> Val {
        match self.p.syms[ix].shape {
            Shape::Table => Val::Table(ix),
            Shape::Function => Val::Func(ix),
            Shape::Value => self.get(Key::Field(ix)),
            _ => Val::Unknown,
        }
    }

    /// Follows a path of steps from its first part. Returns the value, and
    /// the names on the way, which name events for the plugins.
    fn steps(&mut self, first: &Prefix, steps: &[&Suffix]) -> (Val, Vec<String>) {
        let mut trail = Vec::new();
        let mut v = match first {
            Prefix::Name(n) => {
                let name = text(n);
                trail.push(self.find(&name).map_or(name, |b| b.label.clone()));
                self.name(n)
            }
            Prefix::Expression(e) => {
                trail.push(self.label(e).unwrap_or_default());
                self.expr(e)
            }
            _ => Val::Unknown,
        };
        for s in steps {
            v = match s {
                Suffix::Index(Index::Dot { name, .. }) => {
                    let n = text(name);
                    let line = lines(name).0;
                    trail.push(n.clone());
                    self.read_member(&v, &n, line)
                }
                Suffix::Index(Index::Brackets { expression, .. }) => {
                    self.expr(expression);
                    match (string(expression), self.shape(v.clone())) {
                        (Some(n), Val::Map(_, item)) => {
                            trail.push(n);
                            *item
                        }
                        (Some(n), _) => {
                            let line = lines(expression).0;
                            trail.push(n.clone());
                            self.read_member(&v, &n, line)
                        }
                        (None, Val::Map(_, item)) => *item,
                        (None, Val::Outside(_)) => Val::Outside(String::new()),
                        _ => Val::Unknown,
                    }
                }
                Suffix::Call(Call::AnonymousCall(args)) => {
                    let line = lines(args).0;
                    self.call(v, None, &trail, args, line)
                }
                Suffix::Call(Call::MethodCall(m)) => {
                    let n = text(m.name());
                    let line = lines(m.name()).0;
                    let callee = match (&v, n.as_str()) {
                        // Methods of an instance, not children of it.
                        (Val::Node(_), _) => Val::Outside(format!(":{n}")),
                        _ => self.read_member(&v, &n, line),
                    };
                    trail.push(n);
                    let r = self.call(callee, Some(&v), &trail, m.args(), line);
                    if let Some(s) = found_child(&trail, m.args()) {
                        trail.pop();
                        trail.push(s);
                    }
                    r
                }
                _ => v,
            };
        }
        (v, trail)
    }

    /// Reads a member and notes that a test uses it.
    fn read_member(&mut self, v: &Val, name: &str, line: usize) -> Val {
        match self.member(v, name, 0) {
            Some((m, ix)) => {
                if let Some(ix) = ix {
                    self.touch(ix, line);
                }
                m
            }
            None => Val::Unknown,
        }
    }

    /// Walks one call and returns its first result.
    fn call(
        &mut self,
        callee: Val,
        receiver: Option<&Val>,
        trail: &[String],
        args: &FunctionArgs,
        line: usize,
    ) -> Val {
        let exprs = arguments(args);
        let name = trail.last().map_or("", String::as_str);
        if self.p.files[self.f].test && self.test_call(name, &exprs, line) {
            return Val::Unknown;
        }
        let mut vals: Vec<Val> = exprs.iter().map(|e| self.expr(e)).collect();
        match args {
            FunctionArgs::TableConstructor(t) => vals.push(self.table(t)),
            FunctionArgs::String(_) => vals.push(Val::Prim),
            _ => {}
        }
        let first_string = match args {
            FunctionArgs::String(t) => literal(t),
            _ => exprs.first().and_then(|e| string(e)),
        };
        match self.shape(callee.clone()) {
            Val::Func(ix) => {
                self.count(|t| t.mapped += 1);
                self.link(ix, "calls", line, true);
                self.get(Key::Ret(ix))
            }
            Val::Callable(r) => *r,
            Val::Outside(path) => {
                self.count(|t| t.outside += 1);
                self.outside_call(&path, receiver, trail, &exprs, vals, first_string, line)
            }
            Val::Unknown | Val::Nil => {
                self.count(|t| t.unknown += 1);
                self.callbacks(name, trail, &exprs, &vals, line);
                Val::Unknown
            }
            _ => Val::Unknown,
        }
    }

    /// Counts a call site of a mapped file, once.
    fn count(&mut self, f: impl Fn(&mut crate::program::Tally)) {
        if self.emit && !self.p.files[self.f].test {
            f(&mut self.p.tally);
        }
    }

    /// Follows a call of Luau's library, of Roblox or of a package.
    #[allow(clippy::too_many_arguments)]
    fn outside_call(
        &mut self,
        path: &str,
        receiver: Option<&Val>,
        trail: &[String],
        exprs: &[&Expression],
        mut vals: Vec<Val>,
        string: Option<String>,
        line: usize,
    ) -> Val {
        let first = |vals: &mut Vec<Val>| {
            if vals.is_empty() {
                Val::Unknown
            } else {
                vals.swap_remove(0)
            }
        };
        let name = trail.last().map_or("", String::as_str);
        if let (Some(Val::Node(n)), Some(s)) = (receiver, &string) {
            if [
                "GetService",
                "FindService",
                "WaitForChild",
                "FindFirstChild",
            ]
            .contains(&name)
            {
                return self.child(*n, s);
            }
        }
        match path {
            "require" => {
                let to = first(&mut vals);
                return self.require(to, string, line);
            }
            "setmetatable" => return self.setmetatable(exprs, vals, line),
            "table.freeze" | "table.clone" | "assert" | "pairs" | "ipairs" => {
                return first(&mut vals);
            }
            "Instance.new" => return Val::Outside(string.unwrap_or_default()),
            _ => {}
        }
        self.callbacks(name, trail, exprs, &vals, line);
        match path.split('.').next().unwrap_or("") {
            "math" | "string" | "tostring" | "tonumber" | "type" | "typeof" => Val::Prim,
            "table" | "rawget" | "next" | "select" | "unpack" | "getmetatable" => Val::Unknown,
            _ => match (receiver, string) {
                (Some(_), Some(s)) if name == "WaitForChild" || name == "FindFirstChild" => {
                    Val::Outside(s)
                }
                _ => Val::Outside(String::new()),
            },
        }
    }

    /// Follows `setmetatable(data, meta)`: an object of a class, or a class
    /// that builds on another.
    fn setmetatable(&mut self, exprs: &[&Expression], vals: Vec<Val>, line: usize) -> Val {
        let mut vals = vals.into_iter();
        let data = vals.next().unwrap_or_default();
        let class = match vals.next() {
            Some(Val::Table(c)) => c,
            Some(Val::Record(m)) => match m.get("__index") {
                Some(Val::Table(c)) => *c,
                _ => return data,
            },
            _ => return data,
        };
        if let Val::Table(t) = data {
            self.base(t, class, line);
            return data;
        }
        // The fields of a literal become fields of the class.
        if let Some(Expression::TableConstructor(t)) = exprs.first() {
            let object = Val::Meta(Box::new(Val::Unknown), class);
            if let Val::Record(m) = &data {
                for field in t.fields().iter() {
                    if let Field::NameKey { key, .. } = field {
                        let val = m.get(&text(key)).cloned().unwrap_or_default();
                        self.write_member(&object, key, val, None);
                    }
                }
            }
            return object;
        }
        Val::Meta(Box::new(data), class)
    }

    /// Records calls of functions that a call passes on. `pcall(f)` runs f
    /// itself; `signal:Connect(f)` runs it later, so that edge counts as
    /// implied. The plugins look at the same places.
    fn callbacks(
        &mut self,
        name: &str,
        trail: &[String],
        exprs: &[&Expression],
        vals: &[Val],
        line: usize,
    ) {
        let direct = matches!(
            name,
            "pcall" | "xpcall" | "spawn" | "defer" | "delay" | "wrap" | "create"
        );
        let later = matches!(
            name,
            "Connect" | "Once" | "ConnectParallel" | "BindToRenderStep"
        );
        if !direct && !later {
            return;
        }
        for (i, v) in vals.iter().enumerate() {
            let Val::Func(ix) = v else {
                continue;
            };
            // `sort(list, f)` and the arguments after f run nothing here.
            if direct && i > 1 {
                break;
            }
            self.link(*ix, "calls", line, direct);
        }
        if !later {
            return;
        }
        if name == "BindToRenderStep" {
            if let (Some(e), Some(v)) = (exprs.last(), vals.last()) {
                let step = exprs.first().and_then(|e| string(e)).unwrap_or_default();
                let named = format!("BindToRenderStep {step}").trim_end().to_string();
                self.entrance(
                    "roblox-loop",
                    "job",
                    &["RunService".into()],
                    &named,
                    e,
                    v,
                    line,
                );
            }
            return;
        }
        let [before @ .., event, _] = trail else {
            return;
        };
        let (Some(e), Some(v)) = (exprs.first(), vals.first()) else {
            return;
        };
        match event.as_str() {
            "OnServerEvent" | "OnClientEvent" | "Event" => {
                self.entrance("roblox-remote", "message", before, event, e, v, line);
            }
            "Heartbeat" | "Stepped" | "RenderStepped" | "PreAnimation" | "PreRender"
            | "PreSimulation" | "PostSimulation" => {
                self.entrance("roblox-loop", "job", before, event, e, v, line);
            }
            _ => {}
        }
    }

    /// Records an entry point, when its plugin runs.
    #[allow(clippy::too_many_arguments)]
    fn entrance(
        &mut self,
        plugin: &'static str,
        kind: &'static str,
        trail: &[String],
        event: &str,
        e: &Expression,
        v: &Val,
        line: usize,
    ) {
        if !self.emit || self.p.files[self.f].test || !self.plugins.iter().any(|p| p == plugin) {
            return;
        }
        let (handler, inline) = match (v, strip(e), self.cur) {
            (Val::Func(ix), _, _) => (*ix, false),
            (_, Expression::Function(_), Some(cur)) => (cur, true),
            _ => return,
        };
        let owner = trail.last().filter(|t| !t.is_empty());
        self.p.entrances.push(Entrance {
            kind,
            name: owner.map_or(event.to_string(), |o| format!("{o}.{event}")),
            handler,
            inline,
            registrar: self.cur,
            at: (self.f, line),
            plugin,
        });
    }

    // ---- require --------------------------------------------------------

    /// Follows `require(…)` to the module's value.
    fn require(&mut self, to: Val, path: Option<String>, line: usize) -> Val {
        match self.target(&to, path.as_deref()) {
            Ok(f) => {
                if self.emit {
                    self.p.requires[self.f].entry(f).or_insert(line);
                }
                self.get(Key::Export(f))
            }
            Err(name) => {
                if self.emit && !name.is_empty() {
                    self.p.externals[self.f].entry(name.clone()).or_insert(line);
                }
                Val::Outside(name)
            }
        }
    }

    /// Finds the file that a `require` argument names, or the name of an
    /// outside module.
    fn target(&self, to: &Val, path: Option<&str>) -> Result<usize, String> {
        let rel = &self.p.files[self.f].rel;
        if let Some(path) = path {
            let dir = rel.rsplit_once('/').map_or("", |(d, _)| d);
            let init = rel
                .rsplit('/')
                .next()
                .is_some_and(|n| n.starts_with("init."));
            let full = if let Some(rest) = path.strip_prefix("@self") {
                join(dir, rest)
            } else if let Some(rest) = path.strip_prefix('@') {
                let (alias, rest) = rest.split_once('/').unwrap_or((rest, ""));
                self.p.names.alias(rel, alias).and_then(|a| join(a, rest))
            } else if init {
                // An init script stands for its folder, so "./" starts
                // beside the folder.
                join(dir, "..").and_then(|d| join(&d, path))
            } else {
                join(dir, path)
            };
            return full
                .and_then(|p| find_module(&self.p.by_path, &p))
                .ok_or_else(|| path.to_string());
        }
        match to {
            Val::Node(n) => match self.p.tree.nodes[*n].file {
                Some(f) => Ok(f),
                None => Err(self.p.tree.full_name(*n)),
            },
            Val::Outside(name) => {
                let last = name.rsplit('.').next().unwrap_or(name);
                match self.p.names.dependency(rel, last) {
                    Some((_, Some(dir))) => find_module(&self.p.by_path, dir)
                        .or_else(|| find_module(&self.p.by_path, &format!("{dir}/src")))
                        .ok_or_else(|| last.to_string()),
                    Some((package, None)) => Err(package.to_string()),
                    None => Err(last.to_string()),
                }
            }
            _ => Err(String::new()),
        }
    }

    /// Returns the file that an expression requires, when it is a plain
    /// `require(…)`.
    fn required(&mut self, e: &Expression) -> Option<usize> {
        let (first, steps) = chain(e)?;
        let is_require = match first {
            Prefix::Name(n) => text(n) == "require",
            Prefix::Expression(x) => {
                matches!(strip(x), Expression::Var(Var::Name(n)) if text(n) == "require")
            }
            _ => false,
        };
        let [Suffix::Call(Call::AnonymousCall(args))] = steps.as_slice() else {
            return None;
        };
        if !is_require {
            return None;
        }
        let emit = std::mem::replace(&mut self.emit, false);
        let exprs = arguments(args);
        let path = match args {
            FunctionArgs::String(t) => literal(t),
            _ => exprs.first().and_then(|e| string(e)),
        };
        let to = exprs.first().map(|e| self.expr(e)).unwrap_or_default();
        self.emit = emit;
        self.target(&to, path.as_deref()).ok()
    }

    /// Returns the name that a reader knows a value by: the instance's name
    /// in `x:WaitForChild("Borrow")`, `x.Borrow` or `makeRemote("Borrow")`.
    fn label(&self, e: &Expression) -> Option<String> {
        let (first, steps) = chain(e)?;
        match steps.last()? {
            Suffix::Index(Index::Dot { name, .. }) => Some(text(name)),
            Suffix::Call(Call::MethodCall(m)) => {
                arguments(m.args()).first().and_then(|e| string(e))
            }
            Suffix::Call(Call::AnonymousCall(a)) => {
                let library = matches!(first, Prefix::Name(n) if self.find(&text(n)).is_none());
                let s = arguments(a).first().and_then(|e| string(e));
                s.filter(|_| !library)
            }
            _ => None,
        }
    }

    // ---- Tests ----------------------------------------------------------

    /// Walks `describe("…", f)` and `it("…", f)` in a test file. Reports
    /// whether the call was one of them.
    fn test_call(&mut self, name: &str, exprs: &[&Expression], line: usize) -> bool {
        let [title, f, ..] = exprs else {
            return false;
        };
        let (Some(title), Expression::Function(f)) = (string(title), strip(f)) else {
            return false;
        };
        match name.to_lowercase().trim_end_matches(['x', 'f']) {
            "describe" | "context" => {
                self.groups.push(title);
                self.function(f.body(), None, None, "");
                self.groups.pop();
                true
            }
            "it" | "test" | "itfocus" | "itskip" => {
                self.test(byte(f.function_token()), line, &title, f.body());
                true
            }
            _ => false,
        }
    }

    /// Walks one test. It takes a symbol of its own, which never reaches
    /// the map.
    fn test(&mut self, at: usize, line: usize, title: &str, body: &FunctionBody) {
        let ix = match self.p.sym_at.get(&(self.f, at)) {
            Some(&ix) => ix,
            None => {
                let mut name = self.groups.clone();
                name.push(title.to_string());
                let mut s = Sym::new("", Shape::Test, "function", "test", self.f);
                s.line = line;
                s.end_line = lines(body).1;
                s.name = name.join(" / ");
                let ix = self.p.add(s);
                self.p.sym_at.insert((self.f, at), ix);
                ix
            }
        };
        // A member of a returned table also makes a test.
        self.p.syms[ix].shape = Shape::Test;
        self.function(body, Some(ix), None, "");
    }
}

/// Returns a function's first line as written: everything before its body.
fn head(src: &str, node: &impl Node, body: &FunctionBody) -> String {
    let start = node.start_position().map_or(0, |p| p.bytes());
    let end = body
        .return_type()
        .and_then(Node::end_position)
        .or_else(|| body.parameters_parentheses().end_position())
        .map_or(start, |p| p.bytes());
    crate::declare::one_line(closed(src, start, end))
}

/// Returns the child that `x:WaitForChild("…")` finds.
fn found_child(trail: &[String], args: &FunctionArgs) -> Option<String> {
    let finds = ["WaitForChild", "FindFirstChild", "GetService"];
    if !finds.contains(&trail.last()?.as_str()) {
        return None;
    }
    arguments(args).first().and_then(|e| string(e))
}
