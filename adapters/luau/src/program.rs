//! What the passes know about the code: its files, the symbols they declare,
//! and the values that the resolver works with.

use std::collections::{BTreeMap, HashMap};

use crate::comments::Comment;
use crate::rojo::{Names, Tree};
use crate::schema::{Doc, Signature, TypeText};

/// Indexes [`Program::syms`].
pub type SymIx = usize;

/// What the resolver knows about a value. It says [`Val::Unknown`] rather
/// than guess, so an edge that follows a value holds.
#[derive(Debug, Clone, PartialEq, Default)]
pub enum Val {
    /// Nothing known.
    #[default]
    Unknown,
    /// The value nil, which joins with any other value.
    Nil,
    /// A string, number or boolean.
    Prim,
    /// Something that lives outside the code, such as "RunService.Heartbeat".
    Outside(String),
    /// A table that the code declares: a module, a class or a settings table.
    Table(SymIx),
    /// A function that the code declares.
    Func(SymIx),
    /// A value of a declared type.
    Inst(SymIx),
    /// A table with a class as its metatable: the table's own shape, and the
    /// class.
    Meta(Box<Val>, SymIx),
    /// A value that has every one of several shapes, as `A & B` does.
    All(Vec<Val>),
    /// A table by its fields.
    Record(BTreeMap<String, Val>),
    /// A list or a dictionary: its keys and its values.
    Map(Box<Val>, Box<Val>),
    /// A function that no symbol stands for: its first result.
    Callable(Box<Val>),
    /// An instance of the Rojo tree.
    Node(usize),
}

impl Val {
    /// Joins two values that one name may hold. They must agree; nil agrees
    /// with everything.
    pub fn join(self, other: Val) -> Val {
        match (self, other) {
            (Val::Nil, x) | (x, Val::Nil) => x,
            (a, b) if a == b => a,
            _ => Val::Unknown,
        }
    }

    /// Reports whether the value lives outside the code.
    pub fn is_outside(&self) -> bool {
        matches!(
            self,
            Val::Outside(_) | Val::Prim | Val::Node(_) | Val::Record(_) | Val::Map(..)
        )
    }

    /// Cuts a value that nests too deep, so that the passes come to an end.
    pub fn capped(self, depth: usize) -> Val {
        if depth == 0 {
            return match self {
                Val::Record(_) | Val::Map(..) | Val::Callable(_) | Val::Meta(..) | Val::All(_) => {
                    Val::Unknown
                }
                v => v,
            };
        }
        let cap = |v: Box<Val>| Box::new(v.capped(depth - 1));
        match self {
            Val::Record(m) => Val::Record(
                m.into_iter()
                    .map(|(k, v)| (k, v.capped(depth - 1)))
                    .collect(),
            ),
            Val::All(l) => Val::All(l.into_iter().map(|v| v.capped(depth - 1)).collect()),
            Val::Map(k, v) => Val::Map(cap(k), cap(v)),
            Val::Callable(r) => Val::Callable(cap(r)),
            Val::Meta(d, c) => Val::Meta(cap(d), c),
            v => v,
        }
    }
}

/// What a script's file name says about where it runs.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
    /// A module that other code requires.
    Module,
    /// A script that starts by itself: "server", "client" or "plugin".
    Script(&'static str),
}

/// One source file.
#[derive(Debug)]
pub struct File {
    /// The path from the repository root.
    pub path: String,
    /// The path from the folder that the adapter reads.
    pub rel: String,
    /// The start of the file's symbol IDs: the project's name and the path
    /// without its extension.
    pub key: String,
    /// The text.
    pub src: String,
    /// Where the script runs.
    pub role: Role,
    /// Whether the file holds tests. Tests never join the map.
    pub test: bool,
    /// The comments, in source order.
    pub comments: Vec<Comment>,
    /// The line where the code starts.
    pub first_line: usize,
    /// The symbol for the code that runs when a script starts.
    pub body: Option<SymIx>,
    /// The symbol that the module returns.
    pub returned: Option<SymIx>,
}

/// What a symbol stands for, as far as the resolver cares.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Shape {
    /// A table that holds members.
    Table,
    /// A function or method.
    Function,
    /// A type.
    Type,
    /// A field, constant or variable.
    Value,
    /// A test.
    Test,
}

/// One declared thing, before it takes the form of the data format.
#[derive(Debug, Clone)]
pub struct Sym {
    /// The declared name.
    pub name: String,
    /// What the resolver does with it.
    pub shape: Shape,
    /// The neutral kind of the data format.
    pub kind: &'static str,
    /// Luau's own word.
    pub language_kind: String,
    /// The owning symbol; `None` for a symbol at the top of its file.
    pub parent: Option<SymIx>,
    /// The file, by index.
    pub file: usize,
    /// The first line.
    pub line: usize,
    /// The last line.
    pub end_line: usize,
    /// The byte where the declaration starts.
    pub start: usize,
    /// Whether code outside the file may use it.
    pub exported: bool,
    /// Whether `X.__index = X` makes the table a class.
    pub class: bool,
    /// Whether only a Moonwave comment declares it.
    pub documented_only: bool,
    /// Describes a callable.
    pub signature: Option<Signature>,
    /// The declared type.
    pub type_text: Option<TypeText>,
    /// The type parameters as written.
    pub type_params: String,
    /// The value as written, for a constant.
    pub value: String,
    /// Words such as "readonly".
    pub modifiers: Vec<String>,
    /// Attributes as written.
    pub annotations: Vec<String>,
    /// The doc comment.
    pub doc: Option<Doc>,
}

/// Relates two symbols, before their IDs exist.
#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Link {
    /// The user.
    pub from: SymIx,
    /// The thing used.
    pub to: SymIx,
    /// The kind of edge.
    pub kind: &'static str,
}

/// How a link shows in the code.
#[derive(Debug, Clone, Copy)]
pub struct Evidence {
    /// The first line of the use.
    pub line: usize,
    /// How many places make the same use.
    pub count: u32,
    /// Whether the resolver followed the code to it.
    pub exact: bool,
}

/// One way into the code, before IDs exist.
#[derive(Debug, Clone)]
pub struct Entrance {
    /// "message" or "job".
    pub kind: &'static str,
    /// The name that readers see.
    pub name: String,
    /// The function that serves it.
    pub handler: SymIx,
    /// Whether the handler sits inline in the registering code.
    pub inline: bool,
    /// The function that registers it.
    pub registrar: Option<SymIx>,
    /// The file and line of the registration.
    pub at: (usize, usize),
    /// The plugin that found it.
    pub plugin: &'static str,
}

/// Counts what became of the call sites.
#[derive(Debug, Default, Clone, Copy)]
pub struct Tally {
    /// Calls that reach the map.
    pub mapped: usize,
    /// Calls that reach Roblox, Lune, Luau's own library or a package.
    pub outside: usize,
    /// Calls that the resolver cannot follow.
    pub unknown: usize,
}

/// Everything the passes share.
#[derive(Debug)]
pub struct Program {
    /// The source files, sorted by path.
    pub files: Vec<File>,
    /// Maps a path from the root to its file.
    pub by_path: BTreeMap<String, usize>,
    /// The instance tree.
    pub tree: Tree,
    /// The aliases and packages.
    pub names: Names,
    /// Every symbol, tests and their helpers included.
    pub syms: Vec<Sym>,
    /// The members of each symbol, by name.
    pub children: Vec<BTreeMap<String, SymIx>>,
    /// The types of each file, by name.
    pub types: Vec<BTreeMap<String, SymIx>>,
    /// Maps a file and the byte of a declared name to its symbol.
    pub sym_at: HashMap<(usize, usize), SymIx>,
    /// The base class of a class.
    pub bases: BTreeMap<SymIx, SymIx>,
    /// The relations between symbols.
    pub links: BTreeMap<Link, Evidence>,
    /// Which files each file requires.
    pub requires: Vec<BTreeMap<usize, usize>>,
    /// The outside modules that each file requires.
    pub externals: Vec<BTreeMap<String, usize>>,
    /// The ways in that the plugins found.
    pub entrances: Vec<Entrance>,
    /// What became of the call sites in mapped files.
    pub tally: Tally,
}

impl Program {
    /// Adds a symbol and returns its index. A member joins its parent's
    /// members unless the name is taken.
    pub fn add(&mut self, sym: Sym) -> SymIx {
        let ix = self.syms.len();
        if let Some(p) = sym.parent {
            self.children[p].entry(sym.name.clone()).or_insert(ix);
        }
        self.syms.push(sym);
        self.children.push(BTreeMap::new());
        ix
    }

    /// Returns a symbol's path inside its file, such as "Library.borrow".
    pub fn local_path(&self, ix: SymIx) -> String {
        let s = &self.syms[ix];
        match s.parent {
            Some(p) => format!("{}.{}", self.local_path(p), s.name),
            None => s.name.clone(),
        }
    }

    /// Reports whether a symbol belongs on the map.
    pub fn visible(&self, ix: SymIx) -> bool {
        self.syms[ix].shape != Shape::Test && !self.files[self.syms[ix].file].test
    }

    /// Records one use of a symbol.
    pub fn link(&mut self, from: SymIx, to: SymIx, kind: &'static str, line: usize, exact: bool) {
        if from == to && kind != "calls" {
            return;
        }
        let e = self
            .links
            .entry(Link { from, to, kind })
            .or_insert(Evidence {
                line,
                count: 0,
                exact: false,
            });
        e.count += 1;
        e.line = e.line.min(line);
        e.exact |= exact;
    }
}

impl Sym {
    /// Makes a symbol with the given place and no details.
    pub fn new(name: &str, shape: Shape, kind: &'static str, word: &str, file: usize) -> Sym {
        Sym {
            name: name.to_string(),
            shape,
            kind,
            language_kind: word.to_string(),
            parent: None,
            file,
            line: 1,
            end_line: 1,
            start: 0,
            exported: false,
            class: false,
            documented_only: false,
            signature: None,
            type_text: None,
            type_params: String::new(),
            value: String::new(),
            modifiers: Vec::new(),
            annotations: Vec::new(),
            doc: None,
        }
    }
}
