//! Runs the passes in order and writes the document: find the files, declare
//! their symbols, resolve names, place the docs, sort every list.

use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

use full_moon::ast::Ast;
use full_moon::node::Node;

use crate::attach;
use crate::comments;
use crate::declare::declare;
use crate::glob::Globs;
use crate::program::{File, Program, Role, Shape, SymIx, Tally};
use crate::request::Request;
use crate::resolve::resolve;
use crate::rojo::{script_name, Names, Tree};
use crate::schema::{
    AdapterInfo, Container, Doc, Document, Edge, EntryPoint, Location, Meta, Symbol, TestUse, Tool,
    VERSION,
};

/// The adapter's release.
pub const ADAPTER_VERSION: &str = env!("CARGO_PKG_VERSION");

/// The entry-point plugins that the adapter knows.
pub const PLUGINS: &[&str] = &["roblox-loop", "roblox-remote", "roblox-script"];

/// The limits of every run, in plain words.
pub const NOTES: &[&str] = &[
    "Calls through values whose type the adapter cannot tell do not appear.",
    "Code at the top of a module makes no calls on the map; code at the top of a script does.",
    "A function that signal:Connect() receives counts as called by the code that connects it.",
    "Types that only a Moonwave comment names give edges that count as heuristic.",
    "Instances that the Rojo project does not describe, such as those built in Studio, stay out.",
];

/// The test files, when the request names none.
const TESTS: [&str; 6] = [
    "**/*.spec.luau",
    "**/*.spec.lua",
    "**/*.test.luau",
    "**/*.test.lua",
    "**/__tests__/**",
    "tests/**",
];

/// The folders that hold no code of the project.
const SKIP: &[&str] = &["node_modules", "Packages", "ServerPackages", "DevPackages"];

/// Reads the folder that a request names and returns its document.
pub fn run(req: Request) -> anyhow::Result<Document> {
    for e in &req.entry_points {
        if !PLUGINS.contains(&e.plugin.as_str()) {
            anyhow::bail!(
                "the plugin {} is unknown; use one of {}",
                e.plugin,
                PLUGINS.join(", ")
            );
        }
    }
    let root = Path::new(&req.root).canonicalize().map_err(|e| {
        anyhow::anyhow!("read the root {}: {e}; check root in atlas.yaml", req.root)
    })?;
    let repo = if req.repo_root.is_empty() {
        root.clone()
    } else {
        Path::new(&req.repo_root).canonicalize()?
    };
    let prefix = slashes(root.strip_prefix(&repo).unwrap_or(Path::new("")));
    let mut found = Vec::new();
    walk(&root, "", &mut found)?;
    found.sort();

    let include = Globs::new(&req.include);
    let exclude = Globs::new(&req.exclude);
    let tests = if req.tests.is_empty() {
        Globs::new(&TESTS.map(String::from))
    } else {
        Globs::new(&req.tests)
    };
    let code: Vec<String> = found
        .iter()
        .filter(|f| f.ends_with(".luau") || f.ends_with(".lua"))
        .filter(|f| !exclude.matches(f))
        .filter(|f| include.is_empty() || include.matches(f) || tests.matches(f))
        .cloned()
        .collect();

    let project = req.options.project.clone().or_else(|| {
        let default = "default.project.json";
        found.iter().any(|f| f == default).then(|| default.into())
    });
    let mut notes: Vec<String> = NOTES.iter().map(ToString::to_string).collect();
    let mut asts = Vec::new();
    let mut files = Vec::new();
    let mut broken = Vec::new();
    for rel in code {
        let src = std::fs::read_to_string(root.join(&rel))
            .map_err(|e| anyhow::anyhow!("read {rel}: {e}"))?;
        match full_moon::parse(&src) {
            Ok(ast) => {
                files.push(file(&prefix, &rel, src, &ast, tests.matches(&rel)));
                asts.push(ast);
            }
            Err(e) => {
                let why = e.first().map(ToString::to_string).unwrap_or_default();
                broken.push(format!("{rel} ({why})"));
            }
        }
    }
    if files.is_empty() {
        anyhow::bail!(
            "found no Luau file under {}; check root, include and exclude in atlas.yaml",
            req.root
        );
    }
    let paths: Vec<String> = files.iter().map(|f| f.rel.clone()).collect();
    let tree = Tree::new(&root, project.as_deref(), &paths).map_err(anyhow::Error::msg)?;
    let mut names = Names::default();
    for f in &found {
        if f.ends_with(".luaurc") || f.ends_with("wally.toml") {
            names.read(&root, f);
        }
    }
    let folder = root
        .file_name()
        .map_or("project".into(), |n| n.to_string_lossy().into_owned());
    let project_name = tree.name.clone().unwrap_or(folder);
    for f in &mut files {
        f.key = format!("{project_name}/{}", f.key);
    }

    let n = files.len();
    let mut p = Program {
        by_path: paths.into_iter().enumerate().map(|(i, f)| (f, i)).collect(),
        files,
        tree,
        names,
        syms: Vec::new(),
        children: Vec::new(),
        types: vec![BTreeMap::new(); n],
        sym_at: Default::default(),
        bases: BTreeMap::new(),
        links: BTreeMap::new(),
        requires: vec![BTreeMap::new(); n],
        externals: vec![BTreeMap::new(); n],
        entrances: Vec::new(),
        tally: Tally::default(),
    };
    for (f, ast) in asts.iter().enumerate() {
        declare(&mut p, f, ast);
    }
    let plugins: Vec<String> = req.entry_points.iter().map(|e| e.plugin.clone()).collect();
    resolve(&mut p, &asts, &plugins);

    let mut entries = Vec::new();
    let mut refused = Vec::new();
    let mut inside = Vec::new();
    for (f, file) in p.files.iter_mut().enumerate().filter(|(_, f)| !f.test) {
        let got = comments::moonwave(&file.src, &file.rel, &mut file.comments);
        entries.extend(got.entries.into_iter().map(|e| (f, e)));
        refused.extend(got.problems);
        if got.inside > 0 {
            inside.push(format!("{} ({})", file.rel, got.inside));
        }
    }
    let placed = attach::place(&mut p, entries);
    let ids = ids(&p);
    let file_docs = attach::write(&mut p, &placed, &ids);

    let t = p.tally;
    notes.push(format!(
        "Of {} calls, {} reach the map, {} reach code outside it, and {} go through a value of unknown type.",
        t.mapped + t.outside + t.unknown, t.mapped, t.outside, t.unknown
    ));
    let list = |what: &str, items: &[String], notes: &mut Vec<String>| {
        if !items.is_empty() {
            notes.push(format!("{what}: {}.", items.join("; ")));
        }
    };
    list("Files that do not parse stay out", &broken, &mut notes);
    list("Moonwave refuses these comments", &refused, &mut notes);
    list(
        "Moonwave's own site leaves out the comments inside a table or another statement; this map shows them",
        &inside,
        &mut notes,
    );
    let missing: Vec<String> = placed.missing.iter().cloned().collect();
    list(
        "Moonwave comments name classes that none declares",
        &missing,
        &mut notes,
    );
    for line in broken.iter().chain(&refused) {
        eprintln!("acu-adapter-luau: {line}");
    }

    let place = Place {
        prefix: &prefix,
        project: &project_name,
        rojo: project.is_some(),
    };
    let containers = containers(&p, &place, &file_docs);
    let edges = edges(&p, &place, &ids);
    let entry_points = entry_points(&p, &plugins, &ids);
    let tests = test_uses(&p, &ids);
    let symbols = symbols(p, &ids);
    Ok(Document {
        version: VERSION,
        meta: Meta {
            schema_version: VERSION,
            tool: Tool {
                name: "acu-adapter-luau".into(),
                version: ADAPTER_VERSION.into(),
            },
            generated: String::new(),
            commit: String::new(),
            languages: vec!["luau".into()],
            adapters: vec![AdapterInfo {
                name: "luau".into(),
                version: ADAPTER_VERSION.into(),
                language: "luau".into(),
                root: prefix.clone(),
                notes,
            }],
        },
        containers,
        symbols,
        edges,
        entry_points,
        tests,
    })
}

/// Writes a path with forward slashes.
fn slashes(p: &Path) -> String {
    p.to_string_lossy().replace('\\', "/")
}

/// Joins two parts of a path; either may be empty.
fn under(dir: &str, rel: &str) -> String {
    match (dir, rel) {
        ("", r) => r.to_string(),
        (d, "") => d.to_string(),
        (d, r) => format!("{d}/{r}"),
    }
}

/// Lists the files below a folder. Hidden folders and installed packages
/// stay out; `.luaurc` files stay in.
fn walk(dir: &Path, rel: &str, out: &mut Vec<String>) -> anyhow::Result<()> {
    for e in std::fs::read_dir(dir).map_err(|e| anyhow::anyhow!("read {}: {e}", dir.display()))? {
        let e = e?;
        let name = e.file_name().to_string_lossy().into_owned();
        let path = under(rel, &name);
        if e.file_type()?.is_dir() {
            if !name.starts_with('.') && !SKIP.contains(&name.as_str()) {
                walk(&e.path(), &path, out)?;
            }
        } else {
            out.push(path);
        }
    }
    Ok(())
}

/// Describes one file before the passes run.
fn file(prefix: &str, rel: &str, src: String, ast: &Ast, test: bool) -> File {
    let base = rel.rsplit('/').next().unwrap_or(rel);
    let role = match script_name(base).1 {
        "module" => Role::Module,
        kind => Role::Script(kind),
    };
    let key = rel
        .strip_suffix(".luau")
        .or_else(|| rel.strip_suffix(".lua"))
        .unwrap_or(rel);
    let first_line = ast
        .nodes()
        .start_position()
        .or_else(|| ast.eof().start_position())
        .map_or(1, |p| p.line());
    File {
        path: under(prefix, rel),
        rel: rel.to_string(),
        key: key.to_string(),
        comments: comments::collect(ast, &src),
        src,
        role,
        test,
        first_line,
        body: None,
        returned: None,
    }
}

/// Gives every symbol its ID. Where two declarations of a file share a name,
/// the later ones gain their place; a value goes before a type.
fn ids(p: &Program) -> Vec<String> {
    let mut order: Vec<SymIx> = (0..p.syms.len()).collect();
    order.sort_by_key(|&ix| {
        let s = &p.syms[ix];
        (
            s.file,
            s.documented_only,
            s.shape == Shape::Type,
            s.line,
            ix,
        )
    });
    let mut out = vec![String::new(); p.syms.len()];
    let mut seen = BTreeSet::new();
    // Parents come first, so that a member's ID extends its parent's.
    let mut depth = 0;
    let depth_of = |mut ix: SymIx| {
        let mut n = 0;
        while let Some(up) = p.syms[ix].parent {
            ix = up;
            n += 1;
        }
        n
    };
    loop {
        let level: Vec<SymIx> = order
            .iter()
            .copied()
            .filter(|&ix| depth_of(ix) == depth)
            .collect();
        if level.is_empty() {
            return out;
        }
        for ix in level {
            let s = &p.syms[ix];
            let base = match s.parent {
                Some(up) => format!("{}.{}", out[up], s.name),
                None => format!("luau:{}#{}", p.files[s.file].key, s.name),
            };
            let mut id = base.clone();
            if seen.contains(&id) {
                id = format!("{base}@{}:{}", p.files[s.file].path, s.line);
            }
            let mut n = 2;
            while !seen.insert(id.clone()) {
                id = format!("{base}@{}:{}.{n}", p.files[s.file].path, s.line);
                n += 1;
            }
            out[ix] = id;
        }
        depth += 1;
    }
}

/// Where the project sits, for the containers.
struct Place<'a> {
    /// The folder that the adapter reads, from the repository root.
    prefix: &'a str,
    /// The project's name.
    project: &'a str,
    /// Whether a Rojo project file describes it.
    rojo: bool,
}

impl Place<'_> {
    /// Returns the ID of the folder that holds a file.
    fn unit(&self, f: &File) -> String {
        let dir = f.path.rsplit_once('/').map_or("", |(d, _)| d);
        format!("luau:dir:{}", if dir.is_empty() { "." } else { dir })
    }
}

/// Lists the project, its folders and its files.
fn containers(p: &Program, place: &Place, docs: &[Option<Doc>]) -> Vec<Container> {
    let project = format!("luau:proj:{}", place.project);
    let make = |id: String, kind: &str, word: &str, name: &str| Container {
        id,
        kind: kind.into(),
        language_kind: word.into(),
        name: name.into(),
        path: String::new(),
        parent: String::new(),
        language: "luau".into(),
        unit: false,
        doc: None,
        external_imports: Vec::new(),
    };
    let word = if place.rojo {
        "Rojo project"
    } else {
        "project"
    };
    let mut top = make(project.clone(), "module", word, place.project);
    top.path = place.prefix.to_string();
    let mut units: BTreeMap<String, Container> = BTreeMap::new();
    let mut out = vec![top];
    for (i, f) in p.files.iter().enumerate().filter(|(_, f)| !f.test) {
        let id = place.unit(f);
        let dir = f.rel.rsplit_once('/').map_or("", |(d, _)| d);
        let unit = units.entry(id.clone()).or_insert_with(|| {
            let name = if dir.is_empty() { place.project } else { dir };
            let mut c = make(id.clone(), "directory", "folder", name);
            c.path = under(place.prefix, dir);
            c.parent = project.clone();
            c.unit = true;
            c
        });
        for name in p.externals[i].keys() {
            if !unit.external_imports.contains(name) {
                unit.external_imports.push(name.clone());
            }
        }
        let base = f.rel.rsplit('/').next().unwrap_or(&f.rel);
        if script_name(base).0 == "init" && unit.doc.is_none() {
            unit.doc.clone_from(&docs[i]);
        }
        let word = match f.role {
            Role::Module => "module".to_string(),
            Role::Script(kind) => format!("{kind} script"),
        };
        let mut c = make(format!("luau:file:{}", f.path), "file", &word, base);
        c.path.clone_from(&f.path);
        c.parent = id;
        c.doc.clone_from(&docs[i]);
        out.push(c);
    }
    for mut u in units.into_values() {
        u.external_imports.sort();
        out.push(u);
    }
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

/// Replaces symbol numbers with IDs, and drops the symbols off the map.
fn refs(p: &Program, ids: &[String], list: &mut Vec<String>) {
    *list = list
        .iter()
        .filter_map(|r| r.parse::<SymIx>().ok())
        .filter(|&ix| p.visible(ix))
        .map(|ix| ids[ix].clone())
        .collect();
}

/// Lists the symbols of the map.
fn symbols(p: Program, ids: &[String]) -> Vec<Symbol> {
    let mut out = Vec::new();
    for ix in 0..p.syms.len() {
        if !p.visible(ix) {
            continue;
        }
        let s = p.syms[ix].clone();
        let file = &p.files[s.file];
        let mut signature = s.signature;
        for x in signature.iter_mut() {
            for param in x.params.iter_mut().chain(x.results.iter_mut()) {
                refs(&p, ids, &mut param.refs);
            }
        }
        let mut type_text = s.type_text;
        for t in type_text.iter_mut() {
            refs(&p, ids, &mut t.refs);
        }
        out.push(Symbol {
            id: ids[ix].clone(),
            kind: s.kind.into(),
            language_kind: s.language_kind,
            name: s.name,
            parent: s
                .parent
                .map_or_else(|| format!("luau:file:{}", file.path), |up| ids[up].clone()),
            language: "luau".into(),
            exported: s.exported,
            location: Location {
                path: file.path.clone(),
                line: s.line as u32,
                end_line: if s.end_line > s.line {
                    s.end_line as u32
                } else {
                    0
                },
            },
            doc: s.doc,
            type_params: s.type_params,
            signature,
            type_text,
            value: s.value,
            modifiers: s.modifiers,
            annotations: s.annotations,
        });
    }
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

/// Lists the edges between symbols, the overrides, and the imports between
/// folders.
fn edges(p: &Program, place: &Place, ids: &[String]) -> Vec<Edge> {
    let mut out = Vec::new();
    let mut add = |from: &str, to: &str, kind: &str, exact: bool, line: usize, count: u32| {
        out.push(Edge {
            from: from.into(),
            to: to.into(),
            kind: kind.into(),
            confidence: if exact { "exact" } else { "heuristic" }.into(),
            line: line as u32,
            count: if count > 1 { count } else { 0 },
        });
    };
    for (l, e) in &p.links {
        if l.kind != "uses" && p.visible(l.from) && p.visible(l.to) {
            add(&ids[l.from], &ids[l.to], l.kind, e.exact, e.line, e.count);
        }
    }
    for (&class, _) in p.bases.iter().filter(|(&c, _)| p.visible(c)) {
        for (name, &m) in &p.children[class] {
            let mut at = class;
            // A chain of classes that loops ends the search.
            for _ in 0..16 {
                let Some(&up) = p.bases.get(&at) else {
                    break;
                };
                at = up;
                if let Some(&over) = p.children[at].get(name) {
                    let both = [m, over].map(|x| p.syms[x].kind == "method");
                    if both == [true, true] && p.visible(over) {
                        add(&ids[m], &ids[over], "overrides", true, p.syms[m].line, 1);
                    }
                    break;
                }
            }
        }
    }
    let mut imports: BTreeMap<(String, String), u32> = BTreeMap::new();
    for (i, to) in p.requires.iter().enumerate() {
        for &t in to.keys() {
            let (a, b) = (&p.files[i], &p.files[t]);
            let (from, to) = (place.unit(a), place.unit(b));
            if !a.test && !b.test && from != to {
                *imports.entry((from, to)).or_default() += 1;
            }
        }
    }
    for ((from, to), n) in imports {
        add(&from, &to, "imports", true, 0, n);
    }
    out.sort_by(|a, b| (&a.from, &a.kind, &a.to).cmp(&(&b.from, &b.kind, &b.to)));
    out
}

/// Lists the entry points: the scripts, and what the resolver found.
fn entry_points(p: &Program, plugins: &[String], ids: &[String]) -> Vec<EntryPoint> {
    let mut out = Vec::new();
    if plugins.iter().any(|x| x == "roblox-script") {
        for (i, f) in p.files.iter().enumerate().filter(|(_, f)| !f.test) {
            let Some(body) = f.body else {
                continue;
            };
            let name = p.tree.of_file.get(&i).map(|&n| p.tree.full_name(n));
            out.push(EntryPoint {
                id: String::new(),
                kind: "job".into(),
                name: name.filter(|n| !n.is_empty()).unwrap_or(f.rel.clone()),
                handler: ids[body].clone(),
                inline: false,
                registrar: String::new(),
                registered_at: Location {
                    path: f.path.clone(),
                    line: p.syms[body].line as u32,
                    end_line: 0,
                },
                plugin: "roblox-script".into(),
            });
        }
    }
    for e in p.entrances.iter().filter(|e| p.visible(e.handler)) {
        out.push(EntryPoint {
            id: String::new(),
            kind: e.kind.into(),
            name: e.name.clone(),
            handler: ids[e.handler].clone(),
            inline: e.inline,
            registrar: e.registrar.map_or(String::new(), |r| ids[r].clone()),
            registered_at: Location {
                path: p.files[e.at.0].path.clone(),
                line: e.at.1 as u32,
                end_line: 0,
            },
            plugin: e.plugin.into(),
        });
    }
    out.sort_by(|a, b| {
        (&a.kind, &a.name, &a.registered_at).cmp(&(&b.kind, &b.name, &b.registered_at))
    });
    let mut seen = BTreeSet::new();
    for e in &mut out {
        let base = format!("{}:{}", e.kind, e.name);
        let place = format!("{base}@{}:{}", e.registered_at.path, e.registered_at.line);
        e.id = if seen.contains(&base) { place } else { base };
        let mut n = 2;
        while !seen.insert(e.id.clone()) {
            e.id = format!("{}.{n}", e.id);
            n += 1;
        }
    }
    out.sort_by(|a, b| a.id.cmp(&b.id));
    out
}

/// Maps each symbol to the tests that use it, by themselves or through a
/// helper in a test file.
fn test_uses(p: &Program, ids: &[String]) -> BTreeMap<String, Vec<TestUse>> {
    let mut next: BTreeMap<SymIx, Vec<SymIx>> = BTreeMap::new();
    for l in p.links.keys() {
        if p.files[p.syms[l.from].file].test && (l.kind == "uses" || l.kind == "calls") {
            next.entry(l.from).or_default().push(l.to);
        }
    }
    let mut out: BTreeMap<String, Vec<TestUse>> = BTreeMap::new();
    for (t, s) in p.syms.iter().enumerate() {
        if s.shape != Shape::Test {
            continue;
        }
        let file = &p.files[s.file];
        let use_ = TestUse {
            name: format!("{}: {}", file.rel, s.name),
            location: Location {
                path: file.path.clone(),
                line: s.line as u32,
                end_line: if s.end_line > s.line {
                    s.end_line as u32
                } else {
                    0
                },
            },
        };
        let mut seen = BTreeSet::from([t]);
        let mut stack = vec![t];
        while let Some(at) = stack.pop() {
            for &to in next.get(&at).into_iter().flatten() {
                if !seen.insert(to) {
                    continue;
                }
                if p.visible(to) {
                    out.entry(ids[to].clone()).or_default().push(use_.clone());
                } else {
                    stack.push(to);
                }
            }
        }
    }
    for list in out.values_mut() {
        list.sort();
        list.dedup();
    }
    out
}
