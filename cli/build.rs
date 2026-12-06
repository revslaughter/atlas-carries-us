//! Prepares two inputs that acu embeds at compile time.
//!
//! 1. The built viewer (viewer/dist): copied into OUT_DIR, where
//!    `include_dir!` embeds it. Without a built viewer, it writes a page that
//!    says how to build one, so that `cargo build` still succeeds.
//! 2. The adapter manifests (adapters/*/acu-adapter.json): checked, and
//!    written to OUT_DIR as one Rust table that `cli/src/adapter.rs`
//!    includes. Two manifests that claim one plugin fail the build.
//!
//! `cli/src/adapter.rs` also includes this file in its tests, to test the
//! manifest checks.

use std::{env, fs, path::Path, path::PathBuf};

use serde_json::{Map, Value};

/// The name of the manifest file in each adapter's folder.
const MANIFEST: &str = "acu-adapter.json";

/// Copies a folder and everything in it to another place.
fn copy_dir(from: &Path, to: &Path) {
    fs::create_dir_all(to).unwrap();
    for entry in fs::read_dir(from).unwrap() {
        let entry = entry.unwrap();
        let target = to.join(entry.file_name());
        if entry.file_type().unwrap().is_dir() {
            copy_dir(&entry.path(), &target);
        } else {
            fs::copy(entry.path(), target).unwrap();
        }
    }
}

/// Copies the built viewer into `out`, or writes a placeholder page there.
fn embed_viewer(manifest_dir: &Path, out: &Path) {
    let src = manifest_dir.join("../viewer/dist");
    println!("cargo:rerun-if-changed=../viewer/dist");
    let _ = fs::remove_dir_all(out);
    fs::create_dir_all(out).unwrap();
    if src.join("index.html").exists() {
        copy_dir(&src, out);
    } else {
        println!("cargo:warning=viewer/dist is missing; acu will embed a placeholder page. Run `npm run build` in viewer/ first.");
        fs::write(
            out.join("index.html"),
            "<!doctype html><meta charset=utf-8><title>Atlas Carries Us</title>\
             <p>This acu binary holds no viewer. Build it with <code>npm ci &amp;&amp; npm run build</code> \
             in <code>viewer/</code>, then rebuild acu.</p>",
        )
        .unwrap();
    }
}

/// Reads every `<adapters>/*/acu-adapter.json`, in folder order, checks
/// each one and the set, and returns the Rust expression of the table: an
/// array of `Manifest` values. A folder without a manifest adds nothing.
/// The error names the manifest at fault, as `adapters/<folder>/acu-adapter.json`.
pub(crate) fn manifest_table(adapters: &Path) -> Result<String, String> {
    let entries = fs::read_dir(adapters).map_err(|e| {
        format!(
            "cli/build.rs: cannot read the folder {} ({e}); build from a full checkout, then build again",
            adapters.display()
        )
    })?;
    let mut folders: Vec<String> = entries
        .filter_map(Result::ok)
        .filter(|e| e.path().join(MANIFEST).is_file())
        .map(|e| e.file_name().to_string_lossy().into_owned())
        .collect();
    folders.sort();
    let mut owner: Vec<(String, String)> = Vec::new();
    let mut table = String::from("[\n");
    for folder in &folders {
        let file = format!("adapters/{folder}/{MANIFEST}");
        let text = fs::read_to_string(adapters.join(folder).join(MANIFEST)).map_err(|e| {
            format!("cli/build.rs: cannot read {file} ({e}); fix the file, then build again")
        })?;
        let value: Value = serde_json::from_str(&text).map_err(|e| {
            format!("cli/build.rs: {file} holds no valid JSON ({e}); fix it, then build again")
        })?;
        let entry = manifest_entry(folder, &value)
            .map_err(|e| format!("cli/build.rs: {file}: {e}; fix it, then build again"))?;
        for plugin in strings(&value, "plugins").unwrap_or_default() {
            if let Some((_, first)) = owner.iter().find(|(p, _)| *p == plugin) {
                return Err(format!(
                    "cli/build.rs: {first} and {file} both claim the plugin {plugin}; keep it in one manifest, then build again"
                ));
            }
            owner.push((plugin, file.clone()));
        }
        table.push_str(&entry);
    }
    table.push(']');
    Ok(table)
}

/// Checks one manifest and returns it as a Rust `Manifest { .. }` value
/// followed by a comma. `folder` is the adapter's folder, which must equal
/// its `name`.
fn manifest_entry(folder: &str, m: &Value) -> Result<String, String> {
    let m = object(m, "the manifest")?;
    known_keys(
        m,
        "the manifest",
        &[
            "$comment", "name", "title", "plugins", "program", "env", "dev", "hint",
        ],
    )?;
    let name = text(m, "name")?;
    if name != folder {
        return Err(format!(
            "the name {name:?} differs from its folder {folder:?}; use the folder's name"
        ));
    }
    let plugins = strings_in(m, "plugins")?;
    let mut sorted = plugins.clone();
    sorted.sort();
    sorted.dedup();
    if sorted != plugins {
        return Err("plugins must be sorted, each once".to_string());
    }
    let dev = match m.get("dev") {
        None => "None".to_string(),
        Some(d) => format!("Some({})", launcher(d)?),
    };
    Ok(format!(
        "    Manifest {{ name: {name:?}, title: {title:?}, plugins: &{plugins:?}, \
         program: {program:?}, env: &{env}, dev: {dev}, hint: {hint:?} }},\n",
        title = text(m, "title")?,
        program = text(m, "program")?,
        env = pairs(m, "env")?,
        hint = text(m, "hint")?,
    ))
}

/// Checks a manifest's `dev` entry and returns it as a Rust `Launcher`.
fn launcher(d: &Value) -> Result<String, String> {
    let d = object(d, "dev")?;
    known_keys(
        d,
        "dev",
        &["marker", "built", "build", "command", "cwd", "env"],
    )?;
    let command = strings_in(d, "command")?;
    if command.is_empty() {
        return Err("dev.command names no program".to_string());
    }
    let built = optional_text(d, "built")?;
    let build = optional_text(d, "build")?;
    if built.is_some() != build.is_some() {
        return Err("dev gives one of built and build; give both or neither".to_string());
    }
    Ok(format!(
        "Launcher {{ marker: {marker:?}, built: {built:?}, build: {build:?}, command: &{command:?}, \
         cwd: {cwd:?}, env: &{env} }}",
        marker = text(d, "marker")?,
        cwd = optional_text(d, "cwd")?,
        env = pairs(d, "env")?,
    ))
}

/// Returns a JSON object, or an error that names `what`.
fn object<'a>(v: &'a Value, what: &str) -> Result<&'a Map<String, Value>, String> {
    v.as_object()
        .ok_or_else(|| format!("{what} must be a JSON object"))
}

/// Fails on a key that `allowed` does not list, so a typo never hides.
fn known_keys(m: &Map<String, Value>, what: &str, allowed: &[&str]) -> Result<(), String> {
    match m.keys().find(|k| !allowed.contains(&k.as_str())) {
        Some(k) => Err(format!(
            "{what} holds the unknown key {k:?}; use {}",
            allowed.join(", ")
        )),
        None => Ok(()),
    }
}

/// Returns a string that the object must hold, not empty.
fn text(m: &Map<String, Value>, key: &str) -> Result<String, String> {
    match m.get(key).and_then(Value::as_str) {
        Some(s) if !s.is_empty() => Ok(s.to_string()),
        _ => Err(format!("{key} must be a string that is not empty")),
    }
}

/// Returns a string that the object may hold.
fn optional_text(m: &Map<String, Value>, key: &str) -> Result<Option<String>, String> {
    match m.get(key) {
        None => Ok(None),
        Some(_) => text(m, key).map(Some),
    }
}

/// Returns the list of strings that the object must hold under `key`.
fn strings_in(m: &Map<String, Value>, key: &str) -> Result<Vec<String>, String> {
    let list = m
        .get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| format!("{key} must be a list of strings"))?;
    list.iter()
        .map(|v| {
            v.as_str()
                .filter(|s| !s.is_empty())
                .map(str::to_string)
                .ok_or_else(|| format!("{key} must hold strings that are not empty"))
        })
        .collect()
}

/// Returns the strings under `key` of a manifest, or `None` when it holds
/// none.
fn strings(m: &Value, key: &str) -> Option<Vec<String>> {
    strings_in(m.as_object()?, key).ok()
}

/// Returns the map of strings under `key` as a Rust list of pairs, sorted
/// by key. A missing map gives an empty list.
fn pairs(m: &Map<String, Value>, key: &str) -> Result<String, String> {
    let Some(v) = m.get(key) else {
        return Ok("[]".to_string());
    };
    let map = v
        .as_object()
        .ok_or_else(|| format!("{key} must map names to strings"))?;
    let mut out: Vec<(&str, &str)> = Vec::new();
    for (k, v) in map {
        let v = v
            .as_str()
            .ok_or_else(|| format!("{key}.{k} must be a string"))?;
        out.push((k, v));
    }
    out.sort();
    Ok(format!("{out:?}"))
}

/// Embeds the viewer and writes the adapter table; a bad manifest stops the
/// build with a message that names it.
fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    embed_viewer(&manifest_dir, &out_dir.join("viewer"));
    // The folder, so that a new adapter's manifest takes effect too. Cargo
    // has no way to watch only new folders, so it scans the whole tree,
    // and a change in an adapter's build output reruns this script. That
    // costs a rebuild of acu, and misses no manifest.
    println!("cargo:rerun-if-changed=../adapters");
    match manifest_table(&manifest_dir.join("../adapters")) {
        Ok(table) => fs::write(out_dir.join("adapters.rs"), table).unwrap(),
        Err(message) => {
            eprintln!("{message}");
            std::process::exit(1);
        }
    }
}
