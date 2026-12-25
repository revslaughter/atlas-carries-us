//! The instance tree that a Rojo project describes, and the other names that
//! `require` understands: relative paths, `.luaurc` aliases and Wally
//! packages. The adapter reads these files as data and never runs Rojo.

use std::collections::BTreeMap;
use std::path::Path;

use serde_json::Value;

/// One instance of the tree: a service, a folder or a script.
#[derive(Debug, Default)]
pub struct Node {
    /// The instance's name.
    pub name: String,
    /// The instance that holds it; the root holds itself.
    pub parent: usize,
    /// The instances inside it, by name.
    pub children: BTreeMap<String, usize>,
    /// The file that gives the script its code, by index.
    pub file: Option<usize>,
}

/// The instances that the project's files become. Node 0 is the game.
#[derive(Debug)]
pub struct Tree {
    /// Every instance.
    pub nodes: Vec<Node>,
    /// Maps a file's index to its first instance.
    pub of_file: BTreeMap<usize, usize>,
    /// The project's name, when a project file gives one.
    pub name: Option<String>,
}

/// Splits a script's file name into the instance's name and the script's
/// kind: "Shop.server.luau" gives "Shop" and "server".
pub fn script_name(file: &str) -> (&str, &'static str) {
    let stem = file
        .strip_suffix(".luau")
        .or_else(|| file.strip_suffix(".lua"))
        .unwrap_or(file);
    for (suffix, kind) in [
        (".server", "server"),
        (".client", "client"),
        (".plugin", "plugin"),
    ] {
        if let Some(name) = stem.strip_suffix(suffix) {
            return (name, kind);
        }
    }
    (stem, "module")
}

impl Tree {
    /// Builds the tree from a project file and the files under the root. The
    /// paths start at the root. A file that the project leaves out still
    /// joins a tree of its own, so that `script.Parent` works there.
    pub fn new(root: &Path, project: Option<&str>, files: &[String]) -> Result<Tree, String> {
        let mut t = Tree {
            nodes: vec![Node {
                name: "game".into(),
                ..Node::default()
            }],
            of_file: BTreeMap::new(),
            name: None,
        };
        if let Some(p) = project {
            let v = read_json(&root.join(p))?;
            t.name = v["name"].as_str().map(str::to_string);
            let dir = p.rsplit_once('/').map_or("", |(d, _)| d);
            t.mount_tree(root, dir, &v["tree"], 0, files, 0);
        }
        let rest = t.nodes.len();
        t.nodes.push(Node {
            name: String::new(),
            parent: rest,
            ..Node::default()
        });
        for (i, f) in files.iter().enumerate() {
            if !t.of_file.contains_key(&i) {
                t.place(f, i, rest);
            }
        }
        Ok(t)
    }

    /// Finds or adds a child instance.
    fn child(&mut self, parent: usize, name: &str) -> usize {
        if let Some(&n) = self.nodes[parent].children.get(name) {
            return n;
        }
        let n = self.nodes.len();
        self.nodes.push(Node {
            name: name.to_string(),
            parent,
            ..Node::default()
        });
        self.nodes[parent].children.insert(name.to_string(), n);
        n
    }

    /// Adds what one level of a project's `tree` describes.
    fn mount_tree(
        &mut self,
        root: &Path,
        dir: &str,
        v: &Value,
        node: usize,
        files: &[String],
        depth: usize,
    ) {
        let path = v["$path"]
            .as_str()
            .or_else(|| v["$path"]["optional"].as_str());
        if let Some(p) = path {
            if let Some(p) = join(dir, p) {
                self.mount_path(root, &p, node, files, depth);
            }
        }
        for (name, inner) in v.as_object().into_iter().flatten() {
            if !name.starts_with('$') {
                let n = self.child(node, name);
                self.mount_tree(root, dir, inner, n, files, depth);
            }
        }
    }

    /// Mounts a file or a folder at an instance. A folder with a project file
    /// of its own follows that project, as Rojo does.
    fn mount_path(&mut self, root: &Path, path: &str, node: usize, files: &[String], depth: usize) {
        if let Some(i) = files.iter().position(|f| f == path) {
            self.set_file(node, i);
            return;
        }
        let nested = join(path, "default.project.json").filter(|_| !path.is_empty() && depth < 8);
        if let Some(v) = nested.and_then(|p| read_json(&root.join(p)).ok()) {
            self.mount_tree(root, path, &v["tree"], node, files, depth + 1);
            return;
        }
        let prefix = if path.is_empty() {
            String::new()
        } else {
            format!("{path}/")
        };
        for (i, f) in files.iter().enumerate() {
            if let Some(rest) = f.strip_prefix(&prefix) {
                self.place(rest, i, node);
            }
        }
    }

    /// Places a file below an instance: each folder becomes an instance, and
    /// an `init` script becomes the folder itself.
    fn place(&mut self, rel: &str, file: usize, at: usize) {
        let mut node = at;
        let mut parts = rel.split('/').peekable();
        while let Some(p) = parts.next() {
            if parts.peek().is_some() {
                node = self.child(node, p);
                continue;
            }
            let (name, _) = script_name(p);
            if name != "init" {
                node = self.child(node, name);
            }
            self.set_file(node, file);
        }
    }

    /// Gives an instance its code.
    fn set_file(&mut self, node: usize, file: usize) {
        self.nodes[node].file.get_or_insert(file);
        self.of_file.entry(file).or_insert(node);
    }

    /// Names an instance by its path from the game, such as
    /// "ServerScriptService.Server.Shop".
    pub fn full_name(&self, mut node: usize) -> String {
        let mut names = Vec::new();
        while self.nodes[node].parent != node {
            names.push(self.nodes[node].name.as_str());
            node = self.nodes[node].parent;
        }
        names.reverse();
        names.join(".")
    }
}

/// Reads a JSON file.
fn read_json(path: &Path) -> Result<Value, String> {
    let text =
        std::fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    serde_json::from_str(&text).map_err(|e| format!("read {}: {e}", path.display()))
}

/// Joins a folder and a relative path, and resolves "." and "..". Returns
/// `None` for a path that leaves the root.
pub fn join(dir: &str, path: &str) -> Option<String> {
    let mut parts: Vec<&str> = dir.split('/').filter(|p| !p.is_empty()).collect();
    for p in path.split('/') {
        match p {
            "" | "." => {}
            ".." => {
                parts.pop()?;
            }
            _ => parts.push(p),
        }
    }
    Some(parts.join("/"))
}

/// Finds the file that a path without an extension names.
pub fn find_module(files: &BTreeMap<String, usize>, path: &str) -> Option<usize> {
    let base = if path.is_empty() {
        String::new()
    } else {
        format!("{path}/")
    };
    [
        path.to_string(),
        format!("{path}.luau"),
        format!("{path}.lua"),
        format!("{base}init.luau"),
        format!("{base}init.lua"),
    ]
    .iter()
    .find_map(|c| files.get(c).copied())
}

/// The names that configuration files give to modules: `.luaurc` aliases and
/// Wally dependencies, each valid below its file's folder.
#[derive(Debug, Default)]
pub struct Names {
    /// Folder, alias in lower case, and the path it stands for.
    aliases: Vec<(String, String, String)>,
    /// Folder, dependency name and package name.
    dependencies: Vec<(String, String, String)>,
    /// Maps a package's name to its folder.
    packages: BTreeMap<String, String>,
}

impl Names {
    /// Reads one `.luaurc` or `wally.toml`. A file that does not parse adds
    /// nothing.
    pub fn read(&mut self, root: &Path, path: &str) {
        let (dir, name) = path.rsplit_once('/').unwrap_or(("", path));
        let Ok(text) = std::fs::read_to_string(root.join(path)) else {
            return;
        };
        if name == ".luaurc" {
            let v: Value = serde_json::from_str(&text).unwrap_or_default();
            for (alias, target) in v["aliases"].as_object().into_iter().flatten() {
                if let Some(t) = target.as_str().and_then(|t| join(dir, t)) {
                    self.aliases.push((dir.into(), alias.to_lowercase(), t));
                }
            }
            return;
        }
        let mut section = "";
        for line in text.lines() {
            let line = line.trim();
            if line.starts_with('[') {
                section = line.trim_matches(['[', ']']);
                continue;
            }
            let Some((key, value)) = line.split_once('=') else {
                continue;
            };
            let (key, value) = (key.trim().trim_matches('"'), value.trim().trim_matches('"'));
            if section == "package" && key == "name" {
                self.packages.insert(value.into(), dir.into());
            } else if section.ends_with("dependencies") {
                let package = value.split('@').next().unwrap_or(value);
                self.dependencies
                    .push((dir.into(), key.into(), package.into()));
            }
        }
    }

    /// Finds the path that an alias stands for, from the nearest `.luaurc`.
    pub fn alias(&self, from: &str, alias: &str) -> Option<&str> {
        nearest(&self.aliases, from, &alias.to_lowercase())
    }

    /// Finds the package that a dependency names, from the nearest
    /// `wally.toml`, and the package's folder when the project holds it.
    pub fn dependency(&self, from: &str, name: &str) -> Option<(&str, Option<&str>)> {
        let package = nearest(&self.dependencies, from, name)?;
        Some((package, self.packages.get(package).map(String::as_str)))
    }
}

/// Finds the entry with a name whose folder sits nearest above a path.
fn nearest<'a>(list: &'a [(String, String, String)], from: &str, name: &str) -> Option<&'a str> {
    list.iter()
        .filter(|(dir, n, _)| n == name && (dir.is_empty() || from.starts_with(&format!("{dir}/"))))
        .max_by_key(|(dir, _, _)| dir.len())
        .map(|(_, _, t)| t.as_str())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn files_become_instances() {
        let files: Vec<String> = ["a/init.luau", "a/Shop.server.luau", "a/b/C.luau"]
            .map(String::from)
            .to_vec();
        let t = Tree::new(Path::new("."), None, &files).unwrap();
        let a = t.of_file[&0];
        assert_eq!(t.nodes[a].name, "a");
        assert_eq!(t.nodes[t.of_file[&1]].parent, a);
        assert_eq!(t.full_name(t.of_file[&2]), "a.b.C");
    }

    #[test]
    fn paths_stay_in_the_root() {
        assert_eq!(join("a/b", "../c").as_deref(), Some("a/c"));
        assert_eq!(join("a", "../../c"), None);
    }
}
