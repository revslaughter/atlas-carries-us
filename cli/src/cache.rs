//! The cache of adapter output, for a fast start of `acu mcp` and
//! `acu serve -c`. It keeps one adapter's document per language entry in the
//! user's cache folder, with a fingerprint of everything that shapes the
//! output apart from the project's files, and a manifest of those files.
//! A lookup gives a fresh hit when the files match, a stale hit with the
//! changed files when few differ, or a miss. `acu extract`, the studio and
//! `acu check` never read it, so a change to an adapter always shows.
//! docs/plans/agent-index.md, items 4 and 5, describes the design.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::adapter;
use crate::config::{EntryPointPlugin, Language};

/// How a command uses the cache.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lookup {
    /// No lookup: always run the adapters.
    Never,
    /// Use an entry only when no file changed.
    Fresh,
    /// Also use an entry when few files changed, and report them.
    Stale,
}

/// What a command does with the cache: whether it looks entries up, and
/// whether it stores what the adapters produce.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Use {
    /// The kind of lookup.
    pub lookup: Lookup,
    /// Store each new adapter run.
    pub store: bool,
}

impl Use {
    /// No lookup and no store, for `acu extract`, the studio and checks.
    pub const OFF: Use = Use {
        lookup: Lookup::Never,
        store: false,
    };
}

/// Files whose modification time lies this close to the moment acu read
/// them count as unsure: a later edit within the same clock tick would keep
/// the time, so acu hashes them again at the next lookup (git's rule for
/// "racy" files).
const RACY: Duration = Duration::from_secs(2);

/// How many entries acu keeps per language entry.
const KEEP: usize = 3;

/// One file in a manifest: size, modification time in nanoseconds since
/// 1970, and a hash of the content. An empty hash never matches, so the
/// file always counts as changed.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Stamp {
    /// The size in bytes.
    pub size: u64,
    /// The modification time, in nanoseconds since 1970.
    pub mtime: u128,
    /// FNV-1a over the content, in hex; empty when unknown.
    pub hash: String,
    /// True when the time lay too close to the reading to trust.
    #[serde(default)]
    pub racy: bool,
}

/// The files under one language root, by path relative to the root, with
/// `/` between names.
pub type Manifest = BTreeMap<String, Stamp>;

/// One cached adapter run.
#[derive(Serialize, Deserialize)]
struct Entry {
    /// The fingerprint, in full, so a hash collision cannot pass.
    fingerprint: String,
    /// The files when the adapter read them.
    manifest: Manifest,
    /// The adapter's document.
    doc: Value,
    /// The paths that the manifest left out as acu's own files, such as the
    /// output of `acu extract --cache`. A lookup leaves them out too, even
    /// when its command names no output.
    #[serde(default)]
    skipped: Vec<String>,
}

/// Hashes bytes with FNV-1a, 64 bits: fast, and stable across runs and
/// platforms. It finds changes; it guards against no attacker.
pub fn fnv(bytes: &[u8]) -> String {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in bytes {
        h ^= u64::from(*b);
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    format!("{h:016x}")
}

/// Returns acu's cache folder: `acu` under `XDG_CACHE_HOME`, else under
/// `~/Library/Caches` on macOS, `%LOCALAPPDATA%` on Windows and
/// `~/.cache` elsewhere.
pub fn home() -> Option<PathBuf> {
    // The XDG rules say to ignore a relative XDG_CACHE_HOME.
    if let Some(x) = std::env::var_os("XDG_CACHE_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
    {
        return Some(x.join("acu"));
    }
    if cfg!(windows) {
        return std::env::var_os("LOCALAPPDATA")
            .map(|p| PathBuf::from(p).join("acu").join("cache"));
    }
    let home = crate::studio::setup::home()?;
    if cfg!(target_os = "macos") {
        Some(home.join("Library").join("Caches").join("acu"))
    } else {
        Some(home.join(".cache").join("acu"))
    }
}

/// Returns the folder that holds one project's entries: `maps/` and a hash
/// of the project folder's canonical path, with case folded where the file
/// system folds it.
pub fn project_dir(project: &Path) -> Option<PathBuf> {
    let p = project
        .canonicalize()
        .unwrap_or_else(|_| project.to_path_buf());
    let mut key = p.to_string_lossy().to_string();
    if cfg!(any(windows, target_os = "macos")) {
        key = key.to_lowercase();
    }
    Some(home()?.join("maps").join(fnv(key.as_bytes())))
}

/// Deletes the entries of one project, or of every project when `project`
/// is `None`, and returns how many files went.
pub fn clean(project: Option<&Path>) -> Result<usize> {
    let dir = match project {
        Some(p) => project_dir(p),
        None => home().map(|h| h.join("maps")),
    }
    .context("found no cache folder; set XDG_CACHE_HOME")?;
    let mut n = 0;
    if dir.is_dir() {
        n = count_files(&dir);
        std::fs::remove_dir_all(&dir).with_context(|| format!("delete {}", dir.display()))?;
    }
    Ok(n)
}

/// Counts the files under a folder.
fn count_files(dir: &Path) -> usize {
    std::fs::read_dir(dir)
        .map(|r| {
            r.flatten()
                .map(|e| {
                    if e.file_type().is_ok_and(|t| t.is_dir()) {
                        count_files(&e.path())
                    } else {
                        1
                    }
                })
                .sum()
        })
        .unwrap_or(0)
}

/// Folders that the cache's walk skips: downloaded packages and build
/// output that no adapter reads as code. It keeps `vendor`, `dist` and
/// `build`, which an adapter may read.
const CACHE_SKIP: &[&str] = &["node_modules", "target", "__pycache__", "venv"];

/// Lists the files under a root, relative to it: what git tracks plus
/// untracked files that git does not ignore, or, outside git or in a folder
/// that git ignores, a walk. Returns `None` when the walk stopped before it
/// saw every file, since a change past that point would go unseen.
fn list(root: &Path) -> Option<Vec<String>> {
    let walk = || {
        let (files, all) =
            crate::mcp::read::walk_with(root, CACHE_SKIP, crate::mcp::read::MAX_WALK);
        all.then_some(files)
    };
    if !crate::mcp::read::in_git(root) {
        return walk();
    }
    let out = Command::new("git")
        .arg("-C")
        .arg(root)
        .args([
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ])
        .stderr(std::process::Stdio::null())
        .output();
    match out.ok().filter(|o| o.status.success()) {
        Some(o) => {
            let mut v: Vec<String> = o
                .stdout
                .split(|&b| b == 0)
                .filter(|f| !f.is_empty())
                .map(|f| String::from_utf8_lossy(f).to_string())
                .collect();
            v.sort();
            v.dedup();
            Some(v)
        }
        None => walk(),
    }
}

/// Returns a file's size and modification time, or `None` when it is gone.
fn stat(path: &Path) -> Option<(u64, u128)> {
    let m = std::fs::metadata(path).ok()?;
    // git lists a submodule or a nested repository as one path, which is a
    // folder. Its bytes cannot be read, so it would count as changed at
    // every lookup.
    if !m.is_file() {
        return None;
    }
    let t = m
        .modified()
        .ok()?
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    Some((m.len(), t))
}

/// The paths that a manifest leaves out: acu's own config and output,
/// whose changes are no change to the code, and the folders that the
/// language's `exclude` globs name, which the adapter never reads.
pub struct Skip {
    /// acu's own files, relative to the root, with `/` between names.
    files: Vec<String>,
    /// The language's `exclude` globs.
    globs: Vec<globset::GlobMatcher>,
}

impl Skip {
    /// Builds the rules for `root` from absolute paths and globs. A path
    /// outside the root, or a glob that does not compile, adds no rule.
    pub fn new(root: &Path, files: &[PathBuf], globs: &[String]) -> Skip {
        Skip {
            files: files.iter().filter_map(|f| relative(root, f)).collect(),
            globs: globs
                .iter()
                .filter_map(|g| crate::assemble::glob(g).ok())
                .collect(),
        }
    }

    /// Reports whether a manifest leaves out the path `rel`: one of acu's
    /// own files, or a file whose own path or folder matches a glob.
    fn skips(&self, rel: &str) -> bool {
        if self.files.iter().any(|f| f == rel) {
            return true;
        }
        if self.globs.is_empty() {
            return false;
        }
        let mut at = rel;
        loop {
            if self.globs.iter().any(|g| g.is_match(at)) {
                return true;
            }
            match at.rsplit_once('/') {
                Some((up, _)) => at = up,
                None => return false,
            }
        }
    }
}

/// The path from a repository root to a language's root, with a `/` at the
/// end, or nothing when they match: what turns a manifest's path into a
/// path of the map.
pub fn prefix(repo_root: &Path, root: &Path) -> String {
    match relative(repo_root, root) {
        Some(r) if !r.is_empty() => format!("{r}/"),
        _ => String::new(),
    }
}

/// Writes `path` relative to `root`, with `/` between names. Both sides
/// resolve links first; a path that does not exist yet resolves through its
/// folder. Returns `None` for a path outside the root.
fn relative(root: &Path, path: &Path) -> Option<String> {
    let root = root.canonicalize().ok()?;
    let full = match path.canonicalize() {
        Ok(p) => p,
        Err(_) => {
            let dir = match path.parent() {
                Some(d) if !d.as_os_str().is_empty() => d,
                _ => Path::new("."),
            };
            dir.canonicalize().ok()?.join(path.file_name()?)
        }
    };
    let rel = full.strip_prefix(&root).ok()?;
    let parts: Vec<String> = rel
        .components()
        .map(|c| c.as_os_str().to_string_lossy().to_string())
        .collect();
    Some(parts.join("/"))
}

/// Takes the manifest of a root. A file that `known` lists with the same
/// size and time, and that was not unsure there, keeps its hash; every other
/// file gets read and hashed. The paths that `skip` names stay out. Returns
/// `None` when acu cannot list every file under the root.
pub fn manifest(root: &Path, known: Option<&Manifest>, skip: &Skip) -> Option<Manifest> {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let mut m = Manifest::new();
    for rel in list(root)? {
        if skip.skips(&rel) {
            continue;
        }
        let full = root.join(&rel);
        let Some((size, mtime)) = stat(&full) else {
            continue;
        };
        let racy = mtime + RACY.as_nanos() >= now;
        let hash = match known.and_then(|k| k.get(&rel)) {
            Some(s) if s.size == size && s.mtime == mtime && !s.racy && !s.hash.is_empty() => {
                s.hash.clone()
            }
            _ => match std::fs::read(&full) {
                Ok(b) => fnv(&b),
                Err(_) => String::new(),
            },
        };
        m.insert(
            rel,
            Stamp {
                size,
                mtime,
                hash,
                racy,
            },
        );
    }
    Some(m)
}

/// Lists the paths whose content differs between two manifests, sorted:
/// changed, new and deleted files.
pub fn changed(old: &Manifest, new: &Manifest) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for (p, s) in old {
        match new.get(p) {
            Some(n) if !s.hash.is_empty() && n.hash == s.hash => {}
            _ => out.push(p.clone()),
        }
    }
    out.extend(new.keys().filter(|p| !old.contains_key(*p)).cloned());
    out.sort();
    out
}

/// How many changed files a stale hit allows: 50, or 5 % of the manifest
/// when that is more.
pub fn stale_limit(files: usize) -> usize {
    50.max(files / 20)
}

/// Returns a short stamp of a file: size and modification time.
fn file_stamp(p: &Path) -> String {
    match stat(p) {
        Some((s, t)) => format!("{s}:{t}"),
        None => "missing".into(),
    }
}

/// Returns a stamp of a folder tree: file count, total size and newest
/// modification time, skipping build output and downloaded packages.
fn tree_stamp(dir: &Path) -> String {
    let (mut n, mut size, mut newest) = (0u64, 0u64, 0u128);
    let mut todo = vec![dir.to_path_buf()];
    while let Some(d) = todo.pop() {
        let Ok(rd) = std::fs::read_dir(&d) else {
            continue;
        };
        for e in rd.flatten() {
            let name = e.file_name();
            let name = name.to_string_lossy();
            let Ok(ft) = e.file_type() else { continue };
            if ft.is_dir() {
                if !matches!(name.as_ref(), "node_modules" | "target" | ".git") {
                    todo.push(e.path());
                }
            } else if let Some((s, t)) = stat(&e.path()) {
                n += 1;
                size += s;
                newest = newest.max(t);
            }
        }
    }
    format!("{n} files, {size} bytes, newest {newest}")
}

/// Finds a program on the PATH, as the shell would.
fn which(program: &str) -> Option<PathBuf> {
    let p = Path::new(program);
    if p.components().count() > 1 {
        return p.is_file().then(|| p.to_path_buf());
    }
    let paths = std::env::var_os("PATH")?;
    std::env::split_paths(&paths).find_map(|d| {
        let f = d.join(program);
        if f.is_file() {
            Some(f)
        } else {
            let e = f.with_extension("exe");
            e.is_file().then_some(e)
        }
    })
}

/// Runs a short command for a version text, from the cache folder so that
/// no project file steers it; empty on failure. `GOTOOLCHAIN=local` keeps
/// Go from downloading a toolchain.
fn version_of(program: &str, args: &[&str]) -> String {
    let dir = home()
        .filter(|h| h.is_dir())
        .unwrap_or_else(std::env::temp_dir);
    Command::new(program)
        .args(args)
        .current_dir(dir)
        .env("GOTOOLCHAIN", "local")
        .stdin(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .unwrap_or_default()
}

/// Environment variables that change what an adapter finds.
const ENV: &[&str] = &[
    "GOFLAGS",
    "GOOS",
    "GOARCH",
    "GOWORK",
    "GOEXPERIMENT",
    "CGO_ENABLED",
    "NODE_OPTIONS",
    "NODE_PATH",
    "PYTHONPATH",
    "RUSTFLAGS",
    "RUSTUP_TOOLCHAIN",
];

/// Files under a language root that shape an adapter's output although git
/// may ignore them: manifests, lock files and compiler settings.
const DEPS: &[&str] = &[
    "go.mod",
    "go.sum",
    "go.work",
    "go.work.sum",
    "package.json",
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lockb",
    "node_modules/.package-lock.json",
    "tsconfig.json",
    "jsconfig.json",
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "requirements.txt",
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain",
    "rust-toolchain.toml",
];

/// Builds the fingerprint of one language entry: acu's own build, the
/// adapter's program and toolchain, the environment variables that steer
/// it, the entry and its plugins, and the dependency files under the root.
/// Two runs with the same fingerprint and the same files give the same
/// document.
pub fn fingerprint(lang: &Language, plugins: &[&EntryPointPlugin], root: &Path) -> Result<String> {
    let mut f = Vec::new();
    let exe = std::env::current_exe().context("find the acu program")?;
    f.push(format!(
        "acu {} {}",
        env!("CARGO_PKG_VERSION"),
        file_stamp(&exe)
    ));
    let cmd = adapter::command_for(lang)?;
    let program = cmd.get_program().to_string_lossy().to_string();
    let resolved = which(&program);
    f.push(format!(
        "program {program} {}",
        resolved.as_deref().map(file_stamp).unwrap_or_default()
    ));
    for a in cmd.get_args() {
        let a = Path::new(a);
        let mut line = format!("arg {}", a.display());
        if a.is_file() {
            line.push_str(&format!(" {}", file_stamp(a)));
            // `cargo run --manifest-path <Cargo.toml>` builds the adapter
            // from the folder of that file; stamp its source.
            if a.file_name().is_some_and(|n| n == "Cargo.toml") {
                if let Some(dir) = a.parent() {
                    line.push_str(&format!(" crate {}", tree_stamp(dir)));
                }
            }
            // A Node adapter runs from its build folder; stamp all of it.
            if let Some(dist) = a.ancestors().find(|p| p.ends_with("dist")) {
                line.push_str(&format!(" dist {}", tree_stamp(dist)));
            }
            if let Some(ts) = a
                .ancestors()
                .map(|p| p.join("node_modules/typescript/package.json"))
                .find(|p| p.is_file())
            {
                let v: Value =
                    serde_json::from_str(&std::fs::read_to_string(&ts).unwrap_or_default())
                        .unwrap_or_default();
                line.push_str(&format!(
                    " typescript {}",
                    v["version"].as_str().unwrap_or("")
                ));
            }
        }
        f.push(line);
    }
    // An adapter that runs from its source, such as `go run`, gets a stamp of
    // the source folder.
    if let Some(dir) = cmd.get_current_dir() {
        f.push(format!("dir {} {}", dir.display(), tree_stamp(dir)));
    }
    for (k, v) in cmd.get_envs() {
        let v = v
            .map(|v| v.to_string_lossy().to_string())
            .unwrap_or_default();
        let stamp = if Path::new(&v).is_dir() {
            tree_stamp(Path::new(&v))
        } else {
            String::new()
        };
        f.push(format!("env {}={v} {stamp}", k.to_string_lossy()));
    }
    let name = Path::new(&program)
        .file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_default();
    match lang.adapter.as_str() {
        "go" => f.push(format!(
            "toolchain {}",
            version_of("go", &["env", "GOVERSION"])
        )),
        "typescript" | "javascript" => {
            f.push(format!("toolchain {}", version_of("node", &["--version"])))
        }
        "python" => f.push(format!(
            "toolchain {}",
            version_of(
                if name.starts_with("python") {
                    &program
                } else {
                    "python3"
                },
                &["--version"]
            )
        )),
        _ => {}
    }
    let mut vars: Vec<(String, String)> = std::env::vars()
        .filter(|(k, _)| ENV.contains(&k.as_str()) || k.starts_with("ACU_ADAPTER_"))
        .collect();
    vars.sort();
    for (k, v) in vars {
        f.push(format!("var {k}={v}"));
    }
    f.push(format!("language {lang:?}"));
    for p in plugins {
        f.push(format!("plugin {p:?}"));
    }
    for d in DEPS {
        let p = root.join(d);
        if let Ok(b) = std::fs::read(&p) {
            f.push(format!("dep {d} {}", fnv(&b)));
        }
    }
    Ok(f.join("\n"))
}

/// Names one entry: the language entry's place in the config, the entry
/// itself, and the fingerprint.
pub struct Key<'a> {
    /// The place of the language entry in `languages`, from 0.
    pub index: usize,
    /// The language entry.
    pub lang: &'a Language,
    /// The fingerprint, from [`fingerprint`].
    pub fp: &'a str,
}

/// One project's entries.
pub struct Store {
    /// The project's folder in the cache.
    dir: PathBuf,
}

/// What a lookup found.
pub struct Hit {
    /// The adapter's document.
    pub doc: Value,
    /// The files that changed since the adapter read them; empty for a
    /// fresh hit.
    pub changed: Vec<String>,
}

impl Store {
    /// Opens the store of the project in `project`, or `None` when the user
    /// has no cache folder.
    pub fn open(project: &Path) -> Option<Store> {
        Some(Store {
            dir: project_dir(project)?,
        })
    }

    /// The file name stem shared by the entries of one language entry.
    fn prefix(index: usize, lang: &Language) -> String {
        format!("{index}-{}-", lang.adapter)
    }

    /// Returns the file of one entry.
    fn file(&self, key: &Key) -> PathBuf {
        self.dir.join(format!(
            "{}{}.json",
            Store::prefix(key.index, key.lang),
            fnv(key.fp.as_bytes())
        ))
    }

    /// Looks up the entry for a fingerprint and compares its manifest with
    /// the files now. It returns a hit when no file changed, or, for
    /// [`Lookup::Stale`], when at most [`stale_limit`] files did.
    pub fn lookup(&self, key: &Key, root: &Path, exclude: &[PathBuf], how: Lookup) -> Option<Hit> {
        if how == Lookup::Never {
            return None;
        }
        let bytes = std::fs::read(self.file(key)).ok()?;
        let entry: Entry = serde_json::from_slice(&bytes).ok()?;
        if entry.fingerprint != key.fp {
            return None;
        }
        let mut skip = Skip::new(root, exclude, &key.lang.exclude);
        skip.files.extend(entry.skipped.iter().cloned());
        let now = manifest(root, Some(&entry.manifest), &skip)?;
        let changed = changed(&entry.manifest, &now);
        let ok = changed.is_empty()
            || (how == Lookup::Stale && changed.len() <= stale_limit(entry.manifest.len()));
        ok.then_some(Hit {
            doc: entry.doc,
            changed,
        })
    }

    /// Stores one adapter run. `before` holds the manifest taken before the
    /// run; files that changed during the run get an empty hash, so they
    /// count as changed at every lookup. It writes through a temporary file
    /// and a rename, then keeps the newest [`KEEP`] entries of the language
    /// entry. A failure prints one message and stops nothing.
    pub fn store(
        &self,
        key: &Key,
        root: &Path,
        exclude: &[PathBuf],
        before: Manifest,
        doc: &Value,
    ) {
        let skip = Skip::new(root, exclude, &key.lang.exclude);
        let Some(after) = manifest(root, Some(&before), &skip) else {
            return;
        };
        let moved = changed(&before, &after);
        let mut m = before;
        for p in moved {
            if let Some(s) = m.get_mut(&p) {
                s.hash.clear();
            }
        }
        let entry = Entry {
            fingerprint: key.fp.to_string(),
            manifest: m,
            doc: doc.clone(),
            skipped: skip.files,
        };
        if let Err(e) = self.write(key, &entry) {
            eprintln!("acu: could not store the {} adapter's output in the cache: {e:#}; the next start runs it again", key.lang.adapter);
        }
    }

    /// Writes an entry and prunes the older ones.
    fn write(&self, key: &Key, entry: &Entry) -> Result<()> {
        std::fs::create_dir_all(&self.dir)
            .with_context(|| format!("create {}", self.dir.display()))?;
        let target = self.file(key);
        let tmp = self.dir.join(format!(
            ".{}.{}.tmp",
            std::process::id(),
            fnv(target.to_string_lossy().as_bytes())
        ));
        std::fs::write(&tmp, serde_json::to_vec(entry)?)
            .with_context(|| format!("write {}", tmp.display()))?;
        std::fs::rename(&tmp, &target).with_context(|| format!("write {}", target.display()))?;
        let prefix = Store::prefix(key.index, key.lang);
        let mut olds: Vec<(SystemTime, PathBuf)> = std::fs::read_dir(&self.dir)?
            .flatten()
            .filter(|e| e.file_name().to_string_lossy().starts_with(&prefix))
            .filter_map(|e| Some((e.metadata().ok()?.modified().ok()?, e.path())))
            .collect();
        olds.sort_by_key(|o| std::cmp::Reverse(o.0));
        for (_, p) in olds.into_iter().skip(KEEP) {
            // Another acu may prune the same file; a missing file is fine.
            let _ = std::fs::remove_file(p);
        }
        Ok(())
    }
}

/// Says in one line which files changed since a map: the count and the
/// first few paths.
pub fn describe(changed: &[String]) -> String {
    let shown: Vec<&str> = changed.iter().take(5).map(String::as_str).collect();
    format!(
        "{} file{} changed since this map ({}{})",
        changed.len(),
        if changed.len() == 1 { "" } else { "s" },
        shown.join(", "),
        if changed.len() > 5 { ", …" } else { "" }
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Makes a folder outside git with two files.
    fn project() -> tempfile::TempDir {
        let d = tempfile::tempdir().unwrap();
        std::fs::write(d.path().join("a.go"), "package a\n").unwrap();
        std::fs::write(d.path().join("b.go"), "package a\n\nfunc B() {}\n").unwrap();
        d
    }

    /// Makes a language entry for the Go adapter.
    fn go() -> Language {
        serde_json::from_value(serde_json::json!({ "adapter": "go" })).unwrap()
    }

    /// Names the entry of the first language entry with a fingerprint.
    fn key<'a>(lang: &'a Language, fp: &'a str) -> Key<'a> {
        Key { index: 0, lang, fp }
    }

    /// Sets an old modification time, so a file counts as sure.
    fn age(p: &Path) {
        let f = std::fs::File::options().write(true).open(p).unwrap();
        f.set_modified(SystemTime::now() - Duration::from_secs(60))
            .unwrap();
    }

    #[test]
    fn manifests_find_changed_new_and_deleted_files() {
        let d = project();
        let root = d.path();
        let m1 = manifest(root, None, &none()).unwrap();
        assert_eq!(m1.keys().collect::<Vec<_>>(), vec!["a.go", "b.go"]);
        std::fs::write(root.join("a.go"), "package b\n").unwrap();
        std::fs::remove_file(root.join("b.go")).unwrap();
        std::fs::write(root.join("c.go"), "package a\n").unwrap();
        let m2 = manifest(root, Some(&m1), &none()).unwrap();
        assert_eq!(changed(&m1, &m2), vec!["a.go", "b.go", "c.go"]);
        // A rewrite with the same bytes changes nothing.
        let m3 = manifest(root, Some(&m2), &none()).unwrap();
        assert!(changed(&m2, &m3).is_empty());
    }

    #[test]
    fn a_racy_file_gets_hashed_again() {
        let d = project();
        let p = d.path().join("a.go");
        let m1 = manifest(d.path(), None, &none()).unwrap();
        assert!(m1["a.go"].racy, "a file written just now counts as unsure");
        // Same size, same time stamp, other bytes: only a new hash sees it.
        let t = std::fs::metadata(&p).unwrap().modified().unwrap();
        std::fs::write(&p, "package z\n").unwrap();
        std::fs::File::options()
            .write(true)
            .open(&p)
            .unwrap()
            .set_modified(t)
            .unwrap();
        let m2 = manifest(d.path(), Some(&m1), &none()).unwrap();
        assert_eq!(changed(&m1, &m2), vec!["a.go"]);
        // Once old, a file keeps its hash without a read.
        age(&p);
        let m3 = manifest(d.path(), Some(&m2), &none()).unwrap();
        assert!(!m3["a.go"].racy);
    }

    /// Rules that leave nothing out.
    fn none() -> Skip {
        Skip {
            files: Vec::new(),
            globs: Vec::new(),
        }
    }

    #[test]
    fn excluded_paths_stay_out() {
        let d = project();
        std::fs::write(d.path().join("atlas.yaml"), "version: 1\n").unwrap();
        std::fs::create_dir_all(d.path().join("examples/chi")).unwrap();
        std::fs::write(d.path().join("examples/chi/x.go"), "package x\n").unwrap();
        std::fs::write(d.path().join("atlas.json"), "{}").unwrap();
        // The output path does not exist yet when the run starts; it still
        // matches through its folder.
        let skip = Skip::new(
            d.path(),
            &[d.path().join("atlas.yaml"), d.path().join("out.json")],
            &["examples/**".to_string()],
        );
        std::fs::write(d.path().join("out.json"), "{}").unwrap();
        let m = manifest(d.path(), None, &skip).unwrap();
        assert_eq!(
            m.keys().collect::<Vec<_>>(),
            vec!["a.go", "atlas.json", "b.go"]
        );
    }

    #[cfg(unix)]
    #[test]
    fn paths_match_through_a_linked_root() {
        let d = project();
        let link = tempfile::tempdir().unwrap();
        let via = link.path().join("proj");
        std::os::unix::fs::symlink(d.path(), &via).unwrap();
        std::fs::write(d.path().join("atlas.yaml"), "version: 1\n").unwrap();
        let skip = Skip::new(&via, &[via.join("atlas.yaml"), via.join("o.json")], &[]);
        assert_eq!(skip.files, vec!["atlas.yaml", "o.json"]);
    }

    #[test]
    fn a_crate_run_from_source_stamps_its_folder() {
        let d = tempfile::tempdir().unwrap();
        let toml = d.path().join("Cargo.toml");
        std::fs::write(&toml, "[package]\nname = \"x\"\n").unwrap();
        std::fs::create_dir(d.path().join("src")).unwrap();
        std::fs::write(d.path().join("src/main.rs"), "fn main() {}\n").unwrap();
        let lang: Language = serde_json::from_value(serde_json::json!({
            "adapter": "go",
            "command": ["cargo", "run", "--manifest-path", toml.to_string_lossy()],
        }))
        .unwrap();
        let before = fingerprint(&lang, &[], d.path()).unwrap();
        std::fs::write(d.path().join("src/main.rs"), "fn main() { x() }\n").unwrap();
        assert_ne!(before, fingerprint(&lang, &[], d.path()).unwrap());
    }

    #[test]
    fn a_walk_keeps_vendor_and_reports_a_cut() {
        let d = project();
        std::fs::create_dir_all(d.path().join("vendor/x")).unwrap();
        std::fs::write(d.path().join("vendor/x/x.go"), "package x\n").unwrap();
        let m = manifest(d.path(), None, &none()).unwrap();
        assert!(m.contains_key("vendor/x/x.go"), "{:?}", m.keys());
        let (files, all) = crate::mcp::read::walk_with(d.path(), CACHE_SKIP, 2);
        assert_eq!(files.len(), 2);
        assert!(!all, "a walk that stops early says so");
    }

    #[test]
    fn the_stale_prefix_runs_from_the_repository_root() {
        let d = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(d.path().join("corpus/go/chi")).unwrap();
        assert_eq!(
            prefix(d.path(), &d.path().join("corpus/go/chi")),
            "corpus/go/chi/"
        );
        assert_eq!(prefix(d.path(), d.path()), "");
    }

    #[test]
    fn a_lookup_leaves_out_what_the_store_left_out() {
        let cache = tempfile::tempdir().unwrap();
        let store = Store {
            dir: cache.path().join("p"),
        };
        let d = project();
        let root = d.path();
        for f in ["a.go", "b.go"] {
            age(&root.join(f));
        }
        let lang = go();
        let doc = serde_json::json!({ "version": 1, "symbols": [] });
        // `acu extract --cache -o atlas.json` names its output; a later
        // `acu serve -c` names none, yet the new file must not count.
        let out = root.join("atlas.json");
        let before = manifest(
            root,
            None,
            &Skip::new(root, std::slice::from_ref(&out), &[]),
        )
        .unwrap();
        std::fs::write(&out, "{}").unwrap();
        store.store(
            &key(&lang, "fp"),
            root,
            std::slice::from_ref(&out),
            before,
            &doc,
        );
        let hit = store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Fresh)
            .expect("fresh");
        assert!(hit.changed.is_empty(), "{:?}", hit.changed);
    }

    #[test]
    fn a_nested_repository_is_no_file() {
        let d = project();
        let git = |dir: &Path, args: &[&str]| {
            let ok = Command::new("git")
                .arg("-C")
                .arg(dir)
                .args(args)
                .output()
                .unwrap()
                .status
                .success();
            assert!(ok, "git {args:?}");
        };
        git(d.path(), &["init", "-q"]);
        std::fs::create_dir(d.path().join("nested")).unwrap();
        git(&d.path().join("nested"), &["init", "-q"]);
        let m = manifest(d.path(), None, &none()).unwrap();
        assert_eq!(m.keys().collect::<Vec<_>>(), vec!["a.go", "b.go"]);
    }

    #[test]
    fn store_and_lookup_give_fresh_stale_and_miss() {
        let cache = tempfile::tempdir().unwrap();
        let store = Store {
            dir: cache.path().join("p"),
        };
        let d = project();
        let root = d.path();
        for f in ["a.go", "b.go"] {
            age(&root.join(f));
        }
        let lang = go();
        let doc = serde_json::json!({ "version": 1, "symbols": [] });
        let before = manifest(root, None, &none()).unwrap();
        store.store(&key(&lang, "fp"), root, &[], before, &doc);
        let hit = store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Fresh)
            .expect("fresh");
        assert!(hit.changed.is_empty());
        assert_eq!(hit.doc, doc);
        // Another fingerprint misses.
        assert!(store
            .lookup(&key(&lang, "other"), root, &[], Lookup::Stale)
            .is_none());
        // One edit: a stale hit for Stale, a miss for Fresh.
        std::fs::write(root.join("a.go"), "package a\n\nfunc A() {}\n").unwrap();
        assert!(store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Fresh)
            .is_none());
        let stale = store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Stale)
            .expect("stale");
        assert_eq!(stale.changed, vec!["a.go"]);
        assert!(store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Never)
            .is_none());
    }

    #[test]
    fn an_edit_during_the_run_stays_changed() {
        let cache = tempfile::tempdir().unwrap();
        let store = Store {
            dir: cache.path().join("p"),
        };
        let d = project();
        let root = d.path();
        let lang = go();
        let before = manifest(root, None, &none()).unwrap();
        // The person edits while the adapter runs.
        std::fs::write(root.join("b.go"), "package a\n\nfunc C() {}\n").unwrap();
        store.store(&key(&lang, "fp"), root, &[], before, &serde_json::json!({}));
        let hit = store
            .lookup(&key(&lang, "fp"), root, &[], Lookup::Stale)
            .expect("stale");
        assert_eq!(hit.changed, vec!["b.go"]);
    }

    #[test]
    fn the_store_keeps_three_entries_per_language() {
        let cache = tempfile::tempdir().unwrap();
        let store = Store {
            dir: cache.path().join("p"),
        };
        let d = project();
        let lang = go();
        for i in 0..5 {
            let m = manifest(d.path(), None, &none()).unwrap();
            store.store(
                &key(&lang, &format!("fp{i}")),
                d.path(),
                &[],
                m,
                &serde_json::json!({}),
            );
            std::thread::sleep(Duration::from_millis(20));
        }
        assert_eq!(count_files(&store.dir), KEEP);
        assert!(store
            .lookup(&key(&lang, "fp4"), d.path(), &[], Lookup::Stale)
            .is_some());
        assert!(store
            .lookup(&key(&lang, "fp0"), d.path(), &[], Lookup::Stale)
            .is_none());
    }

    #[test]
    fn the_stale_limit_is_fifty_or_five_percent() {
        assert_eq!(stale_limit(10), 50);
        assert_eq!(stale_limit(10_000), 500);
        assert_eq!(
            describe(&["a".into(), "b".into()]),
            "2 files changed since this map (a, b)"
        );
    }
}
