//! Gives symbols and containers their docs. A Moonwave comment wins; a plain
//! comment above the code serves where no Moonwave comment stands.
//!
//! [`place`] finds the symbol of each Moonwave comment, and declares the
//! items that only a comment describes. [`write`] then fills in the text,
//! once every symbol has its ID.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::Value;

use crate::comments::{above, beside, blank_before, opening, Entry};
use crate::docs::{inline, normalise};
use crate::program::{Program, Shape, Sym, SymIx};
use crate::schema::{Doc, Param, Signature, Tag, Throw, TypeText};

/// Pairs each Moonwave comment with the symbol that it documents.
#[derive(Debug, Default)]
pub struct Placed {
    /// The symbol, the file and the comment.
    pub entries: Vec<(SymIx, usize, Entry)>,
    /// The classes that comments declare, by name.
    pub classes: BTreeMap<String, SymIx>,
    /// The names of classes that comments use but none declares.
    pub missing: BTreeSet<String>,
}

/// Finds a symbol without a parent, by its name.
fn top(p: &Program, f: usize, name: &str, shape: Shape) -> Option<SymIx> {
    (0..p.syms.len()).find(|&ix| {
        let s = &p.syms[ix];
        s.file == f && s.parent.is_none() && s.name == name && s.shape == shape
    })
}

/// Finds the symbol whose declaration starts on a line.
fn on_line(p: &Program, f: usize, line: usize, accept: impl Fn(&Sym) -> bool) -> Option<SymIx> {
    (0..p.syms.len()).find(|&ix| {
        let s = &p.syms[ix];
        s.file == f && s.line == line && p.files[f].body != Some(ix) && accept(s)
    })
}

/// Returns the class in a name such as `@prop Library.size`, which Moonwave
/// accepts in place of `@within`.
fn qualified(raw: &str) -> Option<String> {
    raw.lines().find_map(|l| {
        let (tag, rest) = l.trim().split_once(' ')?;
        let tags = ["@prop", "@function", "@method", "@type", "@interface"];
        if !tags.contains(&tag) {
            return None;
        }
        let name = rest.split_whitespace().next()?;
        name.split_once('.').map(|(class, _)| class.to_string())
    })
}

/// Declares an item that only a comment describes.
fn documented(p: &mut Program, f: usize, e: &Entry, parent: Option<SymIx>) -> SymIx {
    let name = e.str("name");
    let (shape, kind, word) = match e.str("kind") {
        "class" => (Shape::Table, "class", "documented class"),
        "function" if e.str("function_type") == "method" => {
            (Shape::Function, "method", "documented method")
        }
        "function" => (Shape::Function, "function", "documented function"),
        "property" => (Shape::Value, "property", "documented property"),
        _ if !e.list("fields").is_empty() => (Shape::Type, "struct", "documented interface"),
        _ => (Shape::Type, "type_alias", "documented type"),
    };
    let mut s = Sym::new(name, shape, kind, word, f);
    s.parent = parent;
    s.line = e.line;
    s.end_line = e.target_line - 1;
    s.exported = true;
    s.documented_only = true;
    p.add(s)
}

/// Finds the symbol of every Moonwave comment.
pub fn place(p: &mut Program, all: Vec<(usize, Entry)>) -> Placed {
    let mut out = Placed::default();
    let mut taken = BTreeSet::new();
    let (classes, items): (Vec<_>, Vec<_>) =
        all.into_iter().partition(|(_, e)| e.str("kind") == "class");
    for (f, e) in classes {
        let name = e.str("name").to_string();
        let ix = on_line(p, f, e.target_line, |s| s.shape == Shape::Table)
            .or_else(|| top(p, f, &name, Shape::Table))
            .or(p.files[f].returned)
            .or(p.files[f].body)
            .filter(|ix| !taken.contains(ix))
            .unwrap_or_else(|| documented(p, f, &e, None));
        taken.insert(ix);
        out.classes.entry(name).or_insert(ix);
        out.entries.push((ix, f, e));
    }
    for (f, e) in items {
        let name = e.str("name").to_string();
        let is_type = e.str("kind") == "type";
        let here = on_line(p, f, e.target_line, |s| {
            s.name == name && (s.shape == Shape::Type) == is_type
        });
        let class_name = e.within.clone().or_else(|| qualified(&e.raw));
        let class = class_name.as_ref().and_then(|c| {
            // `@__index` lets "Library.prototype" name the class too.
            let short = c.split('.').next().unwrap_or(c);
            out.classes
                .get(c)
                .or_else(|| out.classes.get(short))
                .copied()
        });
        if let (None, Some(c)) = (class, &class_name) {
            out.missing.insert(c.clone());
        }
        let member = class.and_then(|c| p.children[c].get(&name).copied());
        let found = if is_type {
            here.or_else(|| p.types[f].get(&name).copied())
        } else {
            here.or(member)
                .or_else(|| top(p, f, &name, Shape::Function))
        };
        let ix = match found.filter(|ix| !taken.contains(ix)) {
            Some(ix) => ix,
            None => {
                let ix = documented(p, f, &e, class);
                if is_type {
                    p.types[f].entry(name).or_insert(ix);
                }
                ix
            }
        };
        taken.insert(ix);
        if p.children[ix].is_empty() {
            for field in e.list("fields") {
                let mut s = Sym::new(
                    text(field, "name"),
                    Shape::Value,
                    "field",
                    "documented field",
                    f,
                );
                s.parent = Some(ix);
                s.line = e.line;
                s.end_line = e.target_line - 1;
                s.exported = true;
                s.documented_only = true;
                p.add(s);
            }
        }
        out.entries.push((ix, f, e));
    }
    out
}

/// Returns a text field of a JSON object, or "".
fn text<'a>(v: &'a Value, key: &str) -> &'a str {
    v[key].as_str().unwrap_or("")
}

/// Resolves the names in docs to symbols.
struct Names<'a> {
    /// What the passes know.
    p: &'a Program,
    /// The ID of each symbol.
    ids: &'a [String],
    /// The classes that Moonwave comments declare.
    classes: &'a BTreeMap<String, SymIx>,
    /// Tables whose name only one mapped file declares.
    unique: BTreeMap<&'a str, Option<SymIx>>,
}

impl<'a> Names<'a> {
    /// Indexes the tables of the program.
    fn new(p: &'a Program, ids: &'a [String], classes: &'a BTreeMap<String, SymIx>) -> Self {
        let mut unique: BTreeMap<&str, Option<SymIx>> = BTreeMap::new();
        for (ix, s) in p.syms.iter().enumerate() {
            if s.shape == Shape::Table && s.parent.is_none() && p.visible(ix) {
                unique
                    .entry(&s.name)
                    .and_modify(|e| *e = None)
                    .or_insert(Some(ix));
            }
        }
        Names {
            p,
            ids,
            classes,
            unique,
        }
    }

    /// Finds what a name in a doc stands for: `Library`, `Library:borrow`,
    /// `Library.borrow` or `/api/Library#borrow`.
    fn find(&self, f: usize, name: &str) -> Option<SymIx> {
        let name = name.strip_prefix("/api/").unwrap_or(name);
        let name = name.trim_end_matches("()");
        let mut parts = name.split(['.', ':', '#']);
        let first = parts.next()?;
        let mut at = top(self.p, f, first, Shape::Table)
            .or_else(|| self.classes.get(first).copied())
            .or_else(|| self.p.types[f].get(first).copied())
            .or_else(|| top(self.p, f, first, Shape::Function))
            .or_else(|| self.unique.get(first).copied().flatten())?;
        for part in parts {
            let file = self.p.syms[at].file;
            at = *self.p.children[at]
                .get(part)
                .or_else(|| self.p.types[file].get(part))?;
        }
        self.p.visible(at).then_some(at)
    }

    /// Resolves a link target or a code span in a doc of a file.
    fn link(&self, f: usize, name: &str) -> Option<String> {
        let word = |c: char| c.is_alphanumeric() || "_.:#/()".contains(c);
        if name.is_empty() || !name.chars().all(word) {
            return None;
        }
        self.find(f, name).map(|ix| format!("sym:{}", self.ids[ix]))
    }

    /// Finds the types that a type's text names.
    fn refs(&self, f: usize, class: Option<SymIx>, type_text: &str) -> Vec<SymIx> {
        let mut out = Vec::new();
        for word in type_text.split(|c: char| !c.is_alphanumeric() && c != '_') {
            let found = class
                .and_then(|c| self.p.children[c].get(word).copied())
                .filter(|&ix| self.p.syms[ix].shape == Shape::Type)
                .or_else(|| self.p.types[f].get(word).copied())
                .or_else(|| self.classes.get(word).copied());
            if let Some(ix) = found.filter(|ix| !word.is_empty() && !out.contains(ix)) {
                out.push(ix);
            }
        }
        out
    }
}

/// What one Moonwave comment adds to its symbol.
struct Addition {
    /// The symbol.
    ix: SymIx,
    /// Its doc.
    doc: Doc,
    /// The signature with the types that the comment names.
    signature: Option<Signature>,
    /// The type that the comment names.
    type_text: Option<TypeText>,
    /// The types that only the comment names, with the kind of edge.
    links: Vec<(SymIx, &'static str)>,
    /// Words such as "yields".
    modifiers: Vec<String>,
    /// Whether the comment marks the item private.
    private: bool,
}

/// Turns Moonwave's output for one comment into a doc.
fn moonwave_doc(names: &Names, f: usize, e: &Entry) -> Doc {
    let resolve = |t: &str, _code: bool| names.link(f, t);
    let line = |t: &str| inline(t, &resolve);
    let mut d = normalise(&e.raw, e.str("desc"), "moonwave", &resolve);
    for p in e.list("params") {
        if !text(p, "desc").is_empty() {
            d.params
                .insert(text(p, "name").into(), line(text(p, "desc")));
        }
    }
    let returns: Vec<String> = e
        .list("returns")
        .iter()
        .filter(|r| !text(r, "desc").is_empty())
        .map(|r| line(text(r, "desc")))
        .collect();
    d.returns = returns.join("; ");
    d.throws = e
        .list("errors")
        .iter()
        .map(|x| Throw {
            type_text: text(x, "lua_type").into(),
            text: line(text(x, "desc")),
        })
        .collect();
    d.see_also = e
        .list("external_types")
        .iter()
        .map(|x| line(&format!("[{}]({})", text(x, "name"), text(x, "url"))))
        .collect();
    let old = &e.data["deprecated"];
    if old.is_object() {
        let version = text(old, "version");
        let why = line(text(old, "desc"));
        d.deprecated = Some(match (version, why.as_str()) {
            ("", why) => why.to_string(),
            (v, "") => format!("Since {}.", line(v)),
            (v, why) => format!("Since {}: {why}", line(v)),
        });
    }
    d.since = e.str("since").into();
    d.tags = e
        .list("tags")
        .iter()
        .filter_map(Value::as_str)
        .map(|t| Tag {
            name: "tag".into(),
            text: line(t),
        })
        .collect();
    if e.flag("unreleased") {
        d.tags.push(Tag {
            name: "unreleased".into(),
            text: String::new(),
        });
    }
    d
}

/// Reports whether a doc says anything beyond its tags for names and types.
fn says(d: &Doc) -> bool {
    !(d.description.is_empty()
        && d.params.is_empty()
        && d.returns.is_empty()
        && d.throws.is_empty()
        && d.tags.is_empty()
        && d.deprecated.is_none())
}

/// Collects what one comment adds to its symbol.
fn addition(names: &Names, ix: SymIx, f: usize, e: &Entry) -> Addition {
    let sym = &names.p.syms[ix];
    let class = e
        .within
        .as_ref()
        .and_then(|c| names.classes.get(c))
        .copied();
    let mut links = Vec::new();
    let mut typed = |t: &str, kind: &'static str| {
        let refs = names.refs(f, class, t);
        links.extend(refs.iter().map(|&r| (r, kind)));
        TypeText {
            text: t.to_string(),
            refs: refs.iter().map(ToString::to_string).collect(),
        }
    };
    let mut signature = None;
    let mut type_text = None;
    match e.str("kind") {
        "function" => {
            let mut s = sym.signature.clone().unwrap_or(Signature {
                type_params: String::new(),
                params: Vec::new(),
                results: Vec::new(),
                text: String::new(),
            });
            let bare = s.params.is_empty() && sym.documented_only;
            for p in e.list("params") {
                let (name, t) = (text(p, "name"), text(p, "lua_type"));
                if bare {
                    let t = typed(t, "param_type");
                    s.params.push(Param {
                        name: name.into(),
                        type_text: t.text,
                        refs: t.refs,
                        rest: name == "...",
                    });
                } else if let Some(p) = s
                    .params
                    .iter_mut()
                    .find(|p| p.name == name && p.type_text.is_empty())
                {
                    let t = typed(t, "param_type");
                    (p.type_text, p.refs) = (t.text, t.refs);
                }
            }
            if s.results.is_empty() {
                for r in e.list("returns") {
                    let t = typed(text(r, "lua_type"), "return_type");
                    s.results.push(Param {
                        name: String::new(),
                        type_text: t.text,
                        refs: t.refs,
                        rest: false,
                    });
                }
            }
            signature = Some(s);
        }
        _ if sym.type_text.is_none() && !e.str("lua_type").is_empty() => {
            type_text = Some(typed(e.str("lua_type"), "field_type"));
        }
        _ => {}
    }
    if sym.shape != Shape::Value {
        links.retain(|(_, kind)| *kind != "field_type");
    }
    let mut modifiers: Vec<String> = e
        .list("realm")
        .iter()
        .filter_map(Value::as_str)
        .map(str::to_lowercase)
        .collect();
    for word in ["yields", "readonly"] {
        if e.flag(word) {
            modifiers.push(word.into());
        }
    }
    Addition {
        ix,
        doc: moonwave_doc(names, f, e),
        signature,
        type_text,
        links,
        modifiers,
        private: e.flag("private") || e.flag("ignore"),
    }
}

/// Writes the docs of every symbol. Returns the docs of the files, by index.
pub fn write(p: &mut Program, placed: &Placed, ids: &[String]) -> Vec<Option<Doc>> {
    let names = Names::new(p, ids, &placed.classes);
    let mut additions = Vec::new();
    let mut fields: Vec<(SymIx, Doc, Option<TypeText>, Vec<SymIx>)> = Vec::new();
    for (ix, f, e) in &placed.entries {
        additions.push(addition(&names, *ix, *f, e));
        let class = e.within.as_ref().and_then(|c| placed.classes.get(c));
        for field in e.list("fields") {
            let Some(&m) = p.children[*ix].get(text(field, "name")) else {
                continue;
            };
            let t = text(field, "lua_type");
            let refs = names.refs(*f, class.copied(), t);
            let own = p.syms[m].documented_only.then(|| TypeText {
                text: t.into(),
                refs: refs.iter().map(ToString::to_string).collect(),
            });
            let desc = text(field, "desc");
            let doc = normalise(desc, desc, "moonwave", &|t, _| names.link(*f, t));
            let links = if own.is_some() { refs } else { Vec::new() };
            fields.push((m, doc, own, links));
        }
    }

    let documented: BTreeSet<SymIx> = placed
        .entries
        .iter()
        .map(|(ix, _, _)| *ix)
        .chain(fields.iter().filter(|x| !x.1.raw.is_empty()).map(|x| x.0))
        .collect();
    let mut plain = Vec::new();
    let mut used = BTreeSet::new();
    for (ix, s) in p.syms.iter().enumerate() {
        let file = &p.files[s.file];
        let own_line = blank_before(&file.src, s.start);
        let skip = documented.contains(&ix) || s.documented_only || file.body == Some(ix);
        if skip || !p.visible(ix) || !own_line {
            continue;
        }
        let found = above(&file.comments, s.line)
            .map(|(_, t)| {
                used.insert((s.file, s.line));
                t
            })
            .or_else(|| {
                let one = s.shape == Shape::Value && s.line == s.end_line;
                one.then(|| beside(&file.comments, s.line)).flatten()
            });
        if let Some(t) = found {
            plain.push((
                ix,
                normalise(&t, &t, "plain", &|t, _| names.link(s.file, t)),
            ));
        }
    }
    // A class that only a comment declares describes its file.
    let mut classes: BTreeMap<usize, Doc> = BTreeMap::new();
    for a in additions.iter().rev() {
        let s = &p.syms[a.ix];
        if s.documented_only && s.kind == "class" && says(&a.doc) {
            classes.insert(s.file, a.doc.clone());
        }
    }
    let openings: Vec<Option<Doc>> = p
        .files
        .iter()
        .enumerate()
        .map(|(f, file)| {
            let (end, t) = opening(&file.comments, file.first_line)?;
            if used.contains(&(f, end)) {
                return None;
            }
            Some(normalise(&t, &t, "plain", &|t, _| names.link(f, t)))
        })
        .collect();

    for (ix, doc) in plain {
        p.syms[ix].doc = Some(doc);
    }
    for a in additions {
        let s = &mut p.syms[a.ix];
        if says(&a.doc) {
            s.doc = Some(a.doc);
        }
        s.signature = a.signature.or(s.signature.take());
        s.type_text = a.type_text.or(s.type_text.take());
        for m in a.modifiers {
            if !s.modifiers.contains(&m) {
                s.modifiers.push(m);
            }
        }
        // Moonwave's site shows every documented item that nothing hides.
        s.exported = !a.private;
        let line = s.line;
        for (to, kind) in a.links {
            p.link(a.ix, to, kind, line, false);
        }
    }
    for (m, doc, t, links) in fields {
        let s = &mut p.syms[m];
        if !doc.raw.is_empty() {
            s.doc = Some(doc);
        }
        s.type_text = t.or(s.type_text.take());
        let line = s.line;
        for to in links {
            p.link(m, to, "field_type", line, false);
        }
    }

    // A module and the value that it returns are one thing to its users, so
    // each takes the doc of the other where it has none.
    openings
        .into_iter()
        .enumerate()
        .map(|(f, opening)| {
            let returned = p.files[f].returned;
            let own = returned
                .or(p.files[f].body)
                .and_then(|ix| p.syms[ix].doc.clone())
                .or_else(|| classes.remove(&f));
            let doc = match (own, opening) {
                (Some(d), _) if d.format == "moonwave" => Some(d),
                (own, opening) => opening.or(own),
            };
            for ix in [returned, p.files[f].body].into_iter().flatten() {
                if p.syms[ix].doc.is_none() {
                    p.syms[ix].doc.clone_from(&doc);
                }
            }
            doc
        })
        .collect()
}
