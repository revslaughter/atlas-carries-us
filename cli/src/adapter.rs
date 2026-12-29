//! Runs language adapters. Each adapter gets one JSON request on standard
//! input (protocol 1) and writes one schema-v1 document to standard output.
//! docs/adapters.md describes the protocol. What acu knows about each
//! adapter in this repository comes from its manifest,
//! `adapters/<name>/acu-adapter.json`, which `cli/build.rs` reads at compile
//! time.

use std::ffi::{OsStr, OsString};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use anyhow::{bail, Context, Result};
use serde_json::{json, Value};

use crate::config::{EntryPointPlugin, Language};

/// What one adapter's manifest (`adapters/<name>/acu-adapter.json`) tells
/// acu. `cli/build.rs` checks each manifest and writes this table at
/// compile time; docs/adapters.md ("Ship an adapter") describes the fields.
struct Manifest {
    /// The adapter's name, as `adapter:` in atlas.yaml gives it. It equals
    /// the adapter's folder under `adapters/`.
    name: &'static str,
    /// The adapter's name for people, such as `TypeScript`.
    title: &'static str,
    /// The built-in entry-point plugins that the adapter runs, sorted.
    plugins: &'static [&'static str],
    /// The adapter's program in a release, such as `acu-adapter-go`.
    program: &'static str,
    /// Variables that acu sets on every run of the adapter, whatever
    /// program runs it.
    env: &'static [(&'static str, &'static str)],
    /// How to run the adapter from its source in this repository, if it can.
    dev: Option<Launcher>,
    /// How to install the adapter's program, for the message when acu
    /// finds none.
    hint: &'static str,
}

/// How to run an adapter from its source in this repository. In `command`,
/// `env` and `cwd`, `{dir}` stands for the adapter's folder (see
/// [`expand`]).
struct Launcher {
    /// A file or folder, relative to the adapter's folder, whose presence
    /// shows that the source is there.
    marker: &'static str,
    /// A file, relative to the adapter's folder, that the source must have
    /// built before it runs.
    built: Option<&'static str>,
    /// The command that makes `built`, for the message when it is missing.
    build: Option<&'static str>,
    /// The program and its arguments.
    command: &'static [&'static str],
    /// The folder to run the program in; without it, acu's own.
    cwd: Option<&'static str>,
    /// Variables to set for the program.
    env: &'static [(&'static str, &'static str)],
}

/// The manifests of the adapters in this repository, sorted by name.
static MANIFESTS: &[Manifest] = &include!(concat!(env!("OUT_DIR"), "/adapters.rs"));

/// Returns the manifest of an adapter in this repository, if it has one.
fn manifest(adapter: &str) -> Option<&'static Manifest> {
    MANIFESTS.iter().find(|m| m.name == adapter)
}

/// The adapter that runs each built-in entry-point plugin, as the adapters'
/// manifests list them.
pub fn plugin_adapter(plugin: &str) -> Option<&'static str> {
    MANIFESTS
        .iter()
        .find(|m| m.plugins.contains(&plugin))
        .map(|m| m.name)
}

/// Returns the names of the adapters in this repository, sorted.
pub fn names() -> impl Iterator<Item = &'static str> {
    MANIFESTS.iter().map(|m| m.name)
}

/// Returns the name of an adapter's program: the manifest's `program`, or
/// `acu-adapter-<name>` for an adapter without a manifest.
pub fn program_name(adapter: &str) -> String {
    manifest(adapter).map_or_else(
        || format!("acu-adapter-{adapter}"),
        |m| m.program.to_string(),
    )
}

/// Replaces `{dir}` at the start of a launcher value with the adapter's
/// folder. `{dir}/a/b` becomes the folder joined with `a` and `b`, so the
/// path takes the system's own separator. Any other value stays as it is.
fn expand(dir: &Path, value: &str) -> OsString {
    if value == "{dir}" {
        return dir.as_os_str().to_owned();
    }
    match value.strip_prefix("{dir}/") {
        Some(rest) => rest
            .split('/')
            .fold(dir.to_path_buf(), |p, part| p.join(part))
            .into_os_string(),
        None => OsString::from(value),
    }
}

/// Returns the command that runs an adapter from its source in `dir`, or
/// `None` when the manifest gives no launcher or the source is not there.
/// It fails when the source has not built the file that it needs.
fn dev_command(m: &Manifest, dir: &Path) -> Result<Option<Command>> {
    let Some(dev) = &m.dev else {
        return Ok(None);
    };
    if !dir.join(dev.marker).exists() {
        return Ok(None);
    }
    if let (Some(built), Some(build)) = (dev.built, dev.build) {
        if !dir.join(built).is_file() {
            bail!(
                "the {} adapter in {} has no build yet; run `{build}`, then run acu again",
                m.title,
                dir.display()
            );
        }
    }
    let mut c = Command::new(expand(dir, dev.command[0]));
    c.args(dev.command[1..].iter().map(|a| expand(dir, a)));
    if let Some(cwd) = dev.cwd {
        c.current_dir(expand(dir, cwd));
    }
    for (k, v) in dev.env {
        c.env(k, expand(dir, v));
    }
    Ok(Some(c))
}

/// Facts about the folder an adapter reads.
pub struct Source {
    /// The absolute folder that the adapter reads.
    pub root: PathBuf,
    /// The repository's root; paths in the output start there.
    pub repo_root: PathBuf,
    /// The commit that the folder holds, when git knows it.
    pub commit: Option<String>,
}

/// Runs git in a folder and returns its trimmed output, or `None` when git
/// fails.
fn git(dir: &Path, args: &[&str]) -> Option<String> {
    let out = Command::new("git")
        .arg("-C")
        .arg(dir)
        .args(args)
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// Finds the folder that one language entry reads, its repository root and
/// its commit.
pub fn source(config_dir: &Path, lang: &Language) -> Result<Source> {
    let root = config_dir.join(lang.root.as_deref().unwrap_or("."));
    let root = plain(
        root.canonicalize()
            .with_context(|| format!("find the {} root {}", lang.adapter, root.display()))?,
    );
    // On Windows, git writes `C:/a/b`; the root takes the same form, so an
    // adapter can find the root inside the repository root.
    let repo_root = git(&root, &["rev-parse", "--show-toplevel"])
        .map(PathBuf::from)
        .map(|p| plain(p.canonicalize().unwrap_or(p)))
        .unwrap_or_else(|| root.clone());
    let commit = git(&root, &["rev-parse", "HEAD"]);
    Ok(Source {
        root,
        repo_root,
        commit,
    })
}

/// Returns a path in the form that most programs read. On Windows,
/// `canonicalize` gives `\\?\C:\a\b`, and Windows reads no `/` after that
/// prefix, so an adapter that joins a file name with `/` fails to open it.
/// acu drops the prefix when the plain form names the same folder (see
/// [`plain_windows`]). On other systems the path stays as it is.
fn plain(p: PathBuf) -> PathBuf {
    #[cfg(windows)]
    if let Some(s) = p.to_str().and_then(plain_windows) {
        return PathBuf::from(s);
    }
    p
}

/// Returns the plain form of a Windows path that starts with `\\?\` and a
/// drive, such as `C:\a\b` for `\\?\C:\a\b`, when that form names the same
/// file. Gives `None` for any other path: a network share, a volume name, a
/// path of 260 characters or more, or a path with a name that Windows reads
/// differently without the prefix (a trailing dot or space, or a device
/// name such as `NUL`).
#[cfg_attr(not(windows), allow(dead_code))]
fn plain_windows(s: &str) -> Option<&str> {
    let rest = s.strip_prefix(r"\\?\")?;
    let b = rest.as_bytes();
    let drive = b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && b[2] == b'\\';
    if !drive || rest.len() >= 260 || rest.contains('/') {
        return None;
    }
    let names_stay = rest[3..]
        .split('\\')
        .filter(|n| !n.is_empty())
        .all(|n| !n.ends_with(['.', ' ']) && !device_name(n));
    names_stay.then_some(rest)
}

/// Reports whether Windows reads a file name as a device without the `\\?\`
/// prefix: `CON`, `PRN`, `AUX`, `NUL`, or `COM` or `LPT` with one digit,
/// also with an extension, such as `nul.txt`.
#[cfg_attr(not(windows), allow(dead_code))]
fn device_name(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or(name).trim_end();
    let upper = stem.to_ascii_uppercase();
    if matches!(upper.as_str(), "CON" | "PRN" | "AUX" | "NUL") {
        return true;
    }
    let digit = |rest: &str| {
        let mut c = rest.chars();
        matches!((c.next(), c.next()), (Some(d), None) if d.is_ascii_digit() || "¹²³".contains(d))
    };
    ["COM", "LPT"]
        .iter()
        .any(|p| upper.strip_prefix(p).is_some_and(digit))
}

/// Picks the program that runs an adapter (see [`program_for`]) and sets
/// the variables that its manifest's `env` names. The Go adapter's manifest
/// sets `GOTOOLCHAIN=local`: else a `toolchain` line in the project's go.mod
/// makes `go` download another toolchain and run it, and the project
/// chooses that toolchain.
pub fn command_for(lang: &Language) -> Result<Command> {
    let mut c = program_for(lang)?;
    if let Some(m) = manifest(&lang.adapter) {
        for (k, v) in m.env {
            c.env(k, v);
        }
    }
    Ok(c)
}

/// Picks the program that runs an adapter, as [`locate`] does, with the
/// places of this process.
fn program_for(lang: &Language) -> Result<Command> {
    let places = Places {
        variable: std::env::var(variable_name(&lang.adapter)).ok(),
        path: std::env::var_os("PATH"),
        exe: std::env::current_exe().ok(),
        adapters: source_adapters(),
    };
    Ok(locate(lang, &places)?.0)
}

/// Returns the folder that holds the adapters' source in the checkout that
/// built acu.
pub fn source_adapters() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("adapters")
}

/// Returns the variable that names the program of an adapter, such as
/// `ACU_ADAPTER_GO`.
pub fn variable_name(adapter: &str) -> String {
    format!("ACU_ADAPTER_{}", adapter.to_uppercase().replace('-', "_"))
}

/// The places where [`locate`] looks for an adapter's program.
pub struct Places {
    /// What the adapter's `ACU_ADAPTER_<NAME>` variable holds.
    pub variable: Option<String>,
    /// The folders of the `PATH`.
    pub path: Option<OsString>,
    /// The `acu` program, or a symbolic link to it.
    pub exe: Option<PathBuf>,
    /// The folder of the adapters' source.
    pub adapters: PathBuf,
}

/// Where [`locate`] found the program of an adapter.
#[derive(Debug, PartialEq, Eq)]
pub enum Origin {
    /// The entry's `command` in atlas.yaml.
    Config,
    /// The `ACU_ADAPTER_<NAME>` variable.
    Variable,
    /// A folder on the `PATH`.
    Path,
    /// The folder that holds the real `acu`, which it names.
    Beside(PathBuf),
    /// The adapter's source folder, which it names.
    Source(PathBuf),
}

/// Picks the program that runs an adapter, in this order: the config's
/// `command`, the ACU_ADAPTER_<NAME> variable, acu-adapter-<name> on PATH,
/// acu-adapter-<name> beside acu itself, and, inside this repository, the
/// adapter's source. Beside acu, the adapter can be a program, or a file or
/// a folder that acu runs with Node, Python, Java or .NET (see
/// [`beside_acu`]).
pub fn locate(lang: &Language, places: &Places) -> Result<(Command, Origin)> {
    if let Some(cmd) = &lang.command {
        if cmd.is_empty() {
            bail!(
                "the {} entry in languages has an empty command",
                lang.adapter
            );
        }
        let mut c = Command::new(&cmd[0]);
        c.args(&cmd[1..]);
        return Ok((c, Origin::Config));
    }
    let var = variable_name(&lang.adapter);
    if let Some(v) = &places.variable {
        let parts: Vec<&str> = v.split_whitespace().collect();
        if !parts.is_empty() {
            let mut c = Command::new(parts[0]);
            c.args(&parts[1..]);
            return Ok((c, Origin::Variable));
        }
    }
    let exe = program_name(&lang.adapter);
    if find_on(places.path.as_deref(), &exe).is_some() {
        return Ok((Command::new(exe), Origin::Path));
    }
    // `cargo build --workspace` puts the Rust and Luau adapters beside acu.
    // The Docker `export` stage puts every adapter of a release there.
    if let Some(dir) = places.exe.as_deref().and_then(exe_dir) {
        if let Some(c) = beside_acu(&dir, &lang.adapter)? {
            return Ok((c, Origin::Beside(dir)));
        }
    }
    let m = manifest(&lang.adapter);
    if let Some(m) = m {
        let dev = places.adapters.join(m.name);
        if let Some(c) = dev_command(m, &dev)? {
            return Ok((c, Origin::Source(dev)));
        }
    }
    bail!(
        "no program runs the {name} adapter. Install {exe} on the PATH ({hint}), \
         set {var}, or give `command` in atlas.yaml",
        name = lang.adapter,
        hint = m.map_or("see the adapter's own docs", |m| m.hint),
    )
}

/// Returns the folder that holds the program at `exe`. It follows symbolic
/// links, so an `acu` that a link on the PATH starts still finds the
/// adapters beside the real program: macOS reports the link's own path. When
/// the path does not resolve, it takes the path as given. On Windows it
/// takes the path as given too, because a resolved path there starts with
/// `\\?\`, which Node and Python may not read.
pub fn exe_dir(exe: &Path) -> Option<PathBuf> {
    let real = if cfg!(windows) {
        exe.to_path_buf()
    } else {
        std::fs::canonicalize(exe).unwrap_or_else(|_| exe.to_path_buf())
    };
    real.parent().map(Path::to_path_buf)
}

/// Returns the Python commands that acu tries for a zip application, the
/// first choice first.
pub fn python_order(windows: bool) -> &'static [&'static [&'static str]] {
    if windows {
        &[&["py", "-3"], &["python"], &["python3"]]
    } else {
        &[&["python3"], &["python"]]
    }
}

/// Returns the command that runs a Python program: the first of `python3`
/// and `python` on the PATH. On Windows the launcher `py -3` comes first,
/// because Windows may hold a `python3` that only opens the Microsoft Store.
/// With none on the PATH it returns the first, so the start fails with a
/// message that names it.
fn python_command() -> Command {
    let order = python_order(cfg!(windows));
    let pick = order
        .iter()
        .find(|c| on_path(c[0]))
        .copied()
        .unwrap_or(order[0]);
    let mut c = Command::new(pick[0]);
    c.args(&pick[1..]);
    c
}

/// Finds the program for an adapter in the folder that holds acu, under the
/// name that the adapter's manifest gives (see [`program_name`]). It returns
/// `None` when nothing of that name sits there. It takes the first of these
/// forms, on every system:
///
/// 1. a file `<program>`, or `<program>.exe`: a program that runs itself;
/// 2. a file `<program>.pyz`, a Python zip application: Python runs it (see
///    [`python_command`]);
/// 3. a file `<program>.jar`: `java -jar` runs it;
/// 4. a folder `<program>` (see [`package_command`]).
fn beside_acu(acu_dir: &Path, adapter: &str) -> Result<Option<Command>> {
    let exe = program_name(adapter);
    let path = acu_dir.join(&exe);
    if path.is_file() || path.with_extension("exe").is_file() {
        return Ok(Some(Command::new(path)));
    }
    let pyz = acu_dir.join(format!("{exe}.pyz"));
    if pyz.is_file() {
        let mut c = python_command();
        c.arg(pyz);
        return Ok(Some(c));
    }
    let jar = acu_dir.join(format!("{exe}.jar"));
    if jar.is_file() {
        let mut c = Command::new("java");
        c.arg("-jar").arg(jar);
        return Ok(Some(c));
    }
    if !path.is_dir() {
        return Ok(None);
    }
    package_command(&path, adapter, &exe).map(Some)
}

/// Returns the command that runs an adapter from its folder beside acu. The
/// folder holds one of these: `<program>.dll`, which `dotnet` runs; a
/// `__main__.py`, for which Python runs the whole folder; or a Node package,
/// for which `node` runs the entry point from the package's `bin` field, or
/// `dist/src/main.js` when `bin` names none. It fails when the folder holds
/// none of them, or when the package has no entry point.
fn package_command(path: &Path, adapter: &str, exe: &str) -> Result<Command> {
    let dll = path.join(format!("{exe}.dll"));
    if dll.is_file() {
        let mut c = Command::new("dotnet");
        c.arg(dll);
        return Ok(c);
    }
    if path.join("__main__.py").is_file() {
        // Python puts the folder that it runs, not the working folder, first
        // on its module path, so no file of the mapped project runs.
        let mut c = python_command();
        c.arg(path);
        return Ok(c);
    }
    let manifest = path.join("package.json");
    if !manifest.is_file() {
        bail!(
            "the folder {} holds no package.json, {exe}.dll or __main__.py; put the {adapter} adapter's package there or remove the folder, then run acu again",
            path.display()
        );
    }
    let text = std::fs::read_to_string(&manifest)
        .with_context(|| format!("read {}", manifest.display()))?;
    let package: Value = serde_json::from_str(&text)
        .with_context(|| format!("read {} as JSON", manifest.display()))?;
    let main = path.join(package_bin(&package, exe).unwrap_or("dist/src/main.js"));
    if !main.is_file() {
        bail!(
            "the {adapter} adapter in {} has no entry point {}; copy the adapter's build (dist/src) into the folder, then run acu again",
            path.display(),
            main.display()
        );
    }
    let mut c = Command::new("node");
    c.arg(main);
    Ok(c)
}

/// Reads the entry point for a program from a package's `bin` field. The
/// field holds one path, or a map from program name to path; a map without
/// the program's name gives its only entry, if it has one.
fn package_bin<'a>(package: &'a Value, exe: &str) -> Option<&'a str> {
    match package.get("bin")? {
        Value::String(s) => Some(s),
        Value::Object(map) => map
            .get(exe)
            .or_else(|| (map.len() == 1).then(|| map.values().next()).flatten())
            .and_then(Value::as_str),
        _ => None,
    }
}

/// Reports whether a program of this name sits in a folder on the `PATH`.
fn on_path(exe: &str) -> bool {
    find_on(std::env::var_os("PATH").as_deref(), exe).is_some()
}

/// Returns the file of the program `exe` in the first folder of `paths` that
/// holds it, with or without `.exe`.
pub fn find_on(paths: Option<&OsStr>, exe: &str) -> Option<PathBuf> {
    std::env::split_paths(paths?).find_map(|p| {
        let f = p.join(exe);
        if f.is_file() {
            return Some(f);
        }
        Some(with_exe(&f)).filter(|f| f.is_file())
    })
}

/// Returns `file` with `.exe` after its whole name, so `python3.13` gives
/// `python3.13.exe`.
pub fn with_exe(file: &Path) -> PathBuf {
    let mut name = file.as_os_str().to_os_string();
    name.push(".exe");
    PathBuf::from(name)
}

/// Reads a stream to its end, one line at a time, and hands each line to
/// acu's standard error and to `progress`. Bytes that are not UTF-8 become
/// replacement characters; the reading never stops early, so the writer
/// never blocks on a full pipe.
pub fn forward_lines(from: impl std::io::Read, progress: &(dyn Fn(&str) + Sync)) {
    use std::io::BufRead;
    let mut r = std::io::BufReader::new(from);
    let mut buf = Vec::new();
    loop {
        buf.clear();
        match r.read_until(b'\n', &mut buf) {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                let line = String::from_utf8_lossy(&buf);
                let line = line.trim_end_matches(['\n', '\r']);
                eprintln!("{line}");
                progress(line);
            }
        }
    }
}

/// Runs one adapter and returns its document. Each line that the adapter
/// writes to standard error goes on to acu's standard error and to
/// `progress`, so the studio can show it.
pub fn run(
    lang: &Language,
    src: &Source,
    plugins: &[&EntryPointPlugin],
    progress: &(dyn Fn(&str) + Sync),
) -> Result<Value> {
    let entry_points: Vec<Value> = plugins
        .iter()
        .map(|p| json!({ "plugin": p.plugin, "options": p.options.clone().unwrap_or(json!({})) }))
        .collect();
    let request = json!({
        "protocol": 1,
        "repoRoot": src.repo_root,
        "root": src.root,
        "include": lang.include,
        "exclude": lang.exclude,
        "tests": lang.tests,
        "options": lang.options.clone().unwrap_or(json!({})),
        "entryPoints": entry_points,
    });
    let mut cmd = command_for(lang)?;
    let mut child = cmd
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .with_context(|| format!("start the {} adapter", lang.adapter))?;
    let mut stdin = child
        .stdin
        .take()
        .context("open the adapter's standard input")?;
    let stderr = child
        .stderr
        .take()
        .context("open the adapter's standard error")?;
    let out = std::thread::scope(|s| -> Result<std::process::Output> {
        s.spawn(move || forward_lines(stderr, progress));
        // Drop standard input after the request, so the adapter sees its end.
        // An adapter that exits before it reads its input closes the pipe.
        // Its exit status says why it failed, so a broken pipe is not an
        // error here: the status check below reports the failure.
        match stdin.write_all(request.to_string().as_bytes()) {
            Ok(()) => {}
            Err(e) if e.kind() == std::io::ErrorKind::BrokenPipe => {}
            Err(e) => return Err(e.into()),
        }
        drop(stdin);
        Ok(child.wait_with_output()?)
    })?;
    if !out.status.success() {
        bail!("the {} adapter failed ({})", lang.adapter, out.status);
    }
    serde_json::from_slice(&out.stdout)
        .with_context(|| format!("read the {} adapter's output as JSON", lang.adapter))
}

/// The manifest checks of `cli/build.rs`, which the tests run on folders of
/// their own.
#[cfg(test)]
#[path = "../build.rs"]
#[allow(dead_code)]
mod build_script;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn built_in_plugins_name_their_adapter() {
        assert_eq!(plugin_adapter("go-chi"), Some("go"));
        assert_eq!(plugin_adapter("express"), Some("typescript"));
        assert_eq!(plugin_adapter("hono"), Some("typescript"));
        assert_eq!(plugin_adapter("sveltekit"), Some("typescript"));
        assert_eq!(plugin_adapter("axum"), Some("rust"));
        assert_eq!(plugin_adapter("clap"), Some("rust"));
        assert_eq!(plugin_adapter("flask"), Some("python"));
        assert_eq!(plugin_adapter("python-main"), Some("python"));
        assert_eq!(plugin_adapter("rails"), None);
    }

    #[test]
    fn every_built_in_plugin_keeps_the_adapter_it_had_before_the_manifests() {
        let before = [
            ("go-chi", "go"),
            ("go-nethttp", "go"),
            ("cobra", "go"),
            ("express", "typescript"),
            ("hono", "typescript"),
            ("sveltekit", "typescript"),
            ("axum", "rust"),
            ("clap", "rust"),
            ("flask", "python"),
            ("fastapi", "python"),
            ("django", "python"),
            ("click", "python"),
            ("typer", "python"),
            ("python-main", "python"),
        ];
        for (plugin, adapter) in before {
            assert_eq!(plugin_adapter(plugin), Some(adapter), "{plugin}");
        }
    }

    #[test]
    fn the_manifests_name_the_programs_and_hints_of_before() {
        for name in ["go", "python", "rust", "typescript"] {
            assert_eq!(program_name(name), format!("acu-adapter-{name}"));
        }
        assert_eq!(program_name("kotlin"), "acu-adapter-kotlin");
        assert_eq!(
            manifest("go").unwrap().hint,
            "go install github.com/revslaughter/atlas-carries-us/adapters/go/cmd/acu-adapter-go@latest"
        );
        assert_eq!(
            manifest("rust").unwrap().hint,
            "cargo install --path adapters/rust from a checkout"
        );
        assert!(manifest("kotlin").is_none());
    }

    /// Returns the folder that a command runs in, if it sets one.
    fn cwd_of(c: &Command) -> Option<PathBuf> {
        c.get_current_dir().map(Path::to_path_buf)
    }

    #[test]
    fn the_source_launchers_run_the_commands_of_before() {
        let dir = folder();
        let d = dir.path();
        let run = |name: &str| dev_command(manifest(name).unwrap(), &d.join(name));

        assert!(run("go").unwrap().is_none(), "no go.mod, no launcher");
        write(&d.join("go/go.mod"), "");
        let go = run("go").unwrap().unwrap();
        assert_eq!(parts(&go), vec!["go", "run", "./cmd/acu-adapter-go"]);
        assert_eq!(cwd_of(&go), Some(d.join("go")));

        write(&d.join("typescript/package.json"), "{}");
        let err = run("typescript").unwrap_err().to_string();
        assert_eq!(
            err,
            format!(
                "the TypeScript adapter in {} has no build yet; run `npm ci && npm run build -w adapters/typescript`, then run acu again",
                d.join("typescript").display()
            )
        );
        write(&d.join("typescript/dist/src/main.js"), "");
        let ts = run("typescript").unwrap().unwrap();
        let main = d
            .join("typescript")
            .join("dist")
            .join("src")
            .join("main.js");
        assert_eq!(
            parts(&ts),
            vec!["node".to_string(), main.display().to_string()]
        );
        assert_eq!(cwd_of(&ts), None);

        write(&d.join("rust/Cargo.toml"), "");
        let rust = run("rust").unwrap().unwrap();
        let toml = d.join("rust").join("Cargo.toml").display().to_string();
        assert_eq!(
            parts(&rust),
            vec![
                "cargo",
                "run",
                "--quiet",
                "--release",
                "-p",
                "acu-adapter-rust",
                "--manifest-path",
                &toml,
                "--"
            ]
        );

        std::fs::create_dir_all(d.join("python/acu_adapter_python")).unwrap();
        let py = run("python").unwrap().unwrap();
        assert_eq!(
            parts(&py),
            vec!["python3", "-P", "-m", "acu_adapter_python"]
        );
        let pythonpath = d.join("python").display().to_string();
        assert_eq!(env_of(&py, "PYTHONPATH"), Some(pythonpath));
    }

    #[test]
    fn dir_expands_to_the_adapter_folder_only_at_the_start() {
        let d = Path::new("a").join("b");
        assert_eq!(expand(&d, "{dir}"), d.as_os_str());
        assert_eq!(
            expand(&d, "{dir}/x/y.js"),
            d.join("x").join("y.js").as_os_str()
        );
        assert_eq!(expand(&d, "x/{dir}"), "x/{dir}");
        assert_eq!(expand(&d, "{dir}x"), "{dir}x");
    }

    /// Writes one manifest into a temporary `adapters` folder.
    fn manifest_file(adapters: &Path, folder: &str, plugins: &[&str]) {
        let m = json!({
            "$comment": "A test manifest.",
            "name": folder,
            "title": folder,
            "plugins": plugins,
            "program": format!("acu-adapter-{folder}"),
            "hint": "none",
        });
        write(
            &adapters.join(folder).join("acu-adapter.json"),
            &m.to_string(),
        );
    }

    #[test]
    fn two_manifests_that_claim_one_plugin_fail_the_build_and_name_both() {
        let dir = folder();
        manifest_file(dir.path(), "alpha", &["shared", "x"]);
        manifest_file(dir.path(), "beta", &["shared"]);
        let err = build_script::manifest_table(dir.path()).unwrap_err();
        assert!(err.contains("adapters/alpha/acu-adapter.json"), "{err}");
        assert!(err.contains("adapters/beta/acu-adapter.json"), "{err}");
        assert!(err.contains("shared"), "{err}");
        assert!(err.starts_with("cli/build.rs: "), "{err}");
    }

    #[test]
    fn the_build_takes_this_repository_s_manifests_and_skips_other_folders() {
        let here = Path::new(env!("CARGO_MANIFEST_DIR")).join("../adapters");
        let table = build_script::manifest_table(&here).unwrap();
        assert_eq!(table.matches("Manifest {").count(), MANIFESTS.len());
        let dir = folder();
        manifest_file(dir.path(), "alpha", &["a"]);
        std::fs::create_dir(dir.path().join("no-manifest")).unwrap();
        let table = build_script::manifest_table(dir.path()).unwrap();
        assert_eq!(table.matches("Manifest {").count(), 1);
    }

    #[test]
    fn the_build_refuses_a_manifest_it_cannot_trust() {
        let cases = [
            (json!({"name": "other"}), "differs from its folder"),
            (json!({"plugins": ["b", "a"]}), "sorted"),
            (json!({"colour": "red"}), "unknown key \"colour\""),
            (
                json!({"dev": {"marker": "m", "command": []}}),
                "names no program",
            ),
            (
                json!({"dev": {"marker": "m", "command": ["x"], "built": "y"}}),
                "give both or neither",
            ),
        ];
        for (change, want) in cases {
            let dir = folder();
            manifest_file(dir.path(), "alpha", &["a"]);
            let file = dir.path().join("alpha/acu-adapter.json");
            let mut m: Value =
                serde_json::from_str(&std::fs::read_to_string(&file).unwrap()).unwrap();
            for (k, v) in change.as_object().unwrap() {
                m[k] = v.clone();
            }
            std::fs::write(&file, m.to_string()).unwrap();
            let err = build_script::manifest_table(dir.path()).unwrap_err();
            assert!(err.contains(want), "{want}: {err}");
            assert!(err.contains("adapters/alpha/acu-adapter.json"), "{err}");
        }
    }

    #[test]
    fn forwarded_lines_survive_bytes_that_are_not_utf8() {
        let mut input = b"one\n".to_vec();
        input.extend_from_slice(&[0xff, 0xfe, b'\n']);
        input.extend(std::iter::repeat_n(b'x', 200_000));
        input.extend_from_slice(b"\nlast\n");
        let seen = std::sync::Mutex::new(Vec::new());
        forward_lines(&input[..], &|l: &str| seen.lock().unwrap().push(l.len()));
        let seen = seen.into_inner().unwrap();
        assert_eq!(seen.len(), 4, "{seen:?}");
        assert_eq!(seen[2], 200_000);
        assert_eq!(seen[3], 4);
    }

    /// Fails when a manifest starts `python -m` without `-P`: Python then
    /// puts the working folder first on the module path, so a file of the
    /// mapped project runs.
    #[test]
    fn python_modules_start_without_the_working_folder_on_their_path() {
        for m in MANIFESTS {
            let Some(dev) = m.dev.as_ref() else { continue };
            let python = dev.command.first().is_some_and(|p| p.starts_with("python"));
            if python && dev.command.contains(&"-m") {
                assert!(dev.command.contains(&"-P"), "{}: add -P", m.name);
            }
        }
    }

    /// Makes an empty folder for one test; it goes away when dropped.
    fn folder() -> tempfile::TempDir {
        tempfile::tempdir().expect("make a temporary folder")
    }

    /// Writes a file and the folders above it.
    fn write(path: &Path, text: &str) {
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::write(path, text).unwrap();
    }

    /// Lists a command's program and arguments as strings.
    fn parts(c: &Command) -> Vec<String> {
        std::iter::once(c.get_program())
            .chain(c.get_args())
            .map(|s| s.to_string_lossy().into_owned())
            .collect()
    }

    /// Reads one language entry from JSON.
    fn language(v: Value) -> Language {
        serde_json::from_value(v).expect("read a language entry")
    }

    /// Returns the value that a command sets for one variable, if any.
    fn env_of(c: &Command, name: &str) -> Option<String> {
        c.get_envs()
            .find(|(k, _)| *k == name)
            .and_then(|(_, v)| v)
            .map(|v| v.to_string_lossy().into_owned())
    }

    #[test]
    fn the_go_adapter_always_runs_with_the_local_toolchain() {
        let given = language(json!({"adapter": "go", "command": ["my-go-adapter", "-v"]}));
        let c = command_for(&given).unwrap();
        assert_eq!(parts(&c), vec!["my-go-adapter", "-v"]);
        assert_eq!(env_of(&c, "GOTOOLCHAIN").as_deref(), Some("local"));
        // The source in this repository runs with `go run`, which reads
        // the same variable.
        let found = command_for(&language(json!({"adapter": "go"}))).unwrap();
        assert_eq!(env_of(&found, "GOTOOLCHAIN").as_deref(), Some("local"));
        let other = language(json!({"adapter": "python", "command": ["py-adapter"]}));
        assert_eq!(env_of(&command_for(&other).unwrap(), "GOTOOLCHAIN"), None);
    }

    #[test]
    fn a_program_beside_acu_runs_itself() {
        let dir = folder();
        let exe = dir.path().join("acu-adapter-go");
        write(&exe, "");
        let c = beside_acu(dir.path(), "go").unwrap().unwrap();
        assert_eq!(parts(&c), vec![exe.display().to_string()]);
    }

    #[test]
    fn a_package_beside_acu_runs_its_bin_with_node() {
        let dir = folder();
        let pkg = dir.path().join("acu-adapter-typescript");
        write(
            &pkg.join("package.json"),
            r#"{"bin": {"acu-adapter-typescript": "lib/run.js"}}"#,
        );
        write(&pkg.join("lib/run.js"), "");
        let c = beside_acu(dir.path(), "typescript").unwrap().unwrap();
        assert_eq!(
            parts(&c),
            vec![
                "node".to_string(),
                pkg.join("lib/run.js").display().to_string()
            ]
        );
    }

    #[test]
    fn a_package_without_bin_runs_dist_src_main() {
        let dir = folder();
        let pkg = dir.path().join("acu-adapter-typescript");
        write(&pkg.join("package.json"), r#"{"name": "x"}"#);
        write(&pkg.join("dist/src/main.js"), "");
        let c = beside_acu(dir.path(), "typescript").unwrap().unwrap();
        assert_eq!(
            parts(&c),
            vec![
                "node".to_string(),
                pkg.join("dist/src/main.js").display().to_string()
            ]
        );
    }

    #[test]
    fn a_package_without_an_entry_point_fails() {
        let dir = folder();
        let pkg = dir.path().join("acu-adapter-typescript");
        write(
            &pkg.join("package.json"),
            r#"{"bin": {"acu-adapter-typescript": "dist/src/main.js"}}"#,
        );
        let err = beside_acu(dir.path(), "typescript").unwrap_err();
        assert!(err.to_string().contains("has no entry point"), "{err}");
    }

    #[test]
    fn a_folder_without_a_package_fails() {
        let dir = folder();
        std::fs::create_dir(dir.path().join("acu-adapter-typescript")).unwrap();
        let err = beside_acu(dir.path(), "typescript").unwrap_err();
        assert!(err.to_string().contains("holds no package.json"), "{err}");
    }

    #[test]
    fn a_zip_application_beside_acu_runs_with_python() {
        let dir = folder();
        let pyz = dir.path().join("acu-adapter-python.pyz");
        write(&pyz, "");
        let c = beside_acu(dir.path(), "python").unwrap().unwrap();
        let p = parts(&c);
        assert!(
            ["py", "python", "python3"].contains(&p[0].as_str()),
            "{p:?}"
        );
        assert_eq!(p.last().unwrap(), &pyz.display().to_string());
    }

    #[test]
    fn a_program_beside_acu_wins_over_a_zip_application() {
        let dir = folder();
        let exe = dir.path().join("acu-adapter-python");
        write(&exe, "");
        write(&dir.path().join("acu-adapter-python.pyz"), "");
        let c = beside_acu(dir.path(), "python").unwrap().unwrap();
        assert_eq!(parts(&c), vec![exe.display().to_string()]);
    }

    #[test]
    fn a_jar_beside_acu_runs_with_java() {
        let dir = folder();
        let jar = dir.path().join("acu-adapter-java.jar");
        write(&jar, "");
        let c = beside_acu(dir.path(), "java").unwrap().unwrap();
        assert_eq!(
            parts(&c),
            vec![
                "java".to_string(),
                "-jar".to_string(),
                jar.display().to_string()
            ]
        );
    }

    #[test]
    fn a_folder_with_a_dll_beside_acu_runs_with_dotnet() {
        let dir = folder();
        let dll = dir
            .path()
            .join("acu-adapter-csharp")
            .join("acu-adapter-csharp.dll");
        write(&dll, "");
        let c = beside_acu(dir.path(), "csharp").unwrap().unwrap();
        assert_eq!(
            parts(&c),
            vec!["dotnet".to_string(), dll.display().to_string()]
        );
    }

    #[test]
    fn a_folder_with_a_python_main_beside_acu_runs_with_python() {
        let dir = folder();
        let package = dir.path().join("acu-adapter-clang");
        write(&package.join("__main__.py"), "");
        let c = beside_acu(dir.path(), "clang").unwrap().unwrap();
        let p = parts(&c);
        assert!(
            ["py", "python", "python3"].contains(&p[0].as_str()),
            "{p:?}"
        );
        assert_eq!(p.last().unwrap(), &package.display().to_string());
    }

    #[cfg(unix)]
    #[test]
    fn a_link_to_acu_starts_each_packed_adapter_of_the_real_folder() {
        let dir = folder();
        let real = dir.path().join("real");
        write(&real.join("acu"), "");
        for file in [
            "acu-adapter-luau",
            "acu-adapter-java.jar",
            "acu-adapter-csharp/acu-adapter-csharp.dll",
            "acu-adapter-clang/__main__.py",
        ] {
            write(&real.join(file), "");
        }
        std::fs::create_dir(dir.path().join("bin")).unwrap();
        let link = dir.path().join("bin").join("acu");
        std::os::unix::fs::symlink(real.join("acu"), &link).unwrap();
        let real = std::fs::canonicalize(&real).unwrap();
        for (adapter, runs) in [
            ("luau", "acu-adapter-luau"),
            ("java", "acu-adapter-java.jar"),
            ("csharp", "acu-adapter-csharp/acu-adapter-csharp.dll"),
            ("clang", "acu-adapter-clang"),
        ] {
            let places = Places {
                variable: None,
                path: None,
                exe: Some(link.clone()),
                adapters: dir.path().join("no-source"),
            };
            let (c, origin) = locate(&language(json!({"adapter": adapter})), &places).unwrap();
            assert_eq!(origin, Origin::Beside(real.clone()), "{adapter}");
            let want = real.join(runs).display().to_string();
            assert_eq!(parts(&c).last(), Some(&want), "{adapter}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn a_link_to_acu_finds_the_folder_of_the_real_program() {
        let dir = folder();
        let real = dir.path().join("real").join("acu");
        write(&real, "");
        let link_dir = dir.path().join("bin");
        std::fs::create_dir(&link_dir).unwrap();
        std::os::unix::fs::symlink(&real, link_dir.join("acu")).unwrap();
        let want = std::fs::canonicalize(dir.path().join("real")).unwrap();
        assert_eq!(exe_dir(&link_dir.join("acu")), Some(want));
    }

    #[test]
    fn a_path_that_does_not_resolve_keeps_its_folder() {
        let dir = folder();
        let missing = dir.path().join("gone").join("acu");
        assert_eq!(exe_dir(&missing), Some(dir.path().join("gone")));
    }

    #[test]
    fn nothing_beside_acu_gives_none() {
        let dir = folder();
        assert!(beside_acu(dir.path(), "typescript").unwrap().is_none());
    }

    #[test]
    fn bin_reads_a_path_or_a_map() {
        let exe = "acu-adapter-typescript";
        assert_eq!(package_bin(&json!({"bin": "a.js"}), exe), Some("a.js"));
        let both = json!({"bin": {"acu-adapter-typescript": "b.js", "other": "c.js"}});
        assert_eq!(package_bin(&both, exe), Some("b.js"));
        let one = json!({"bin": {"other": "c.js"}});
        assert_eq!(package_bin(&one, exe), Some("c.js"));
        let two = json!({"bin": {"one": "c.js", "two": "d.js"}});
        assert_eq!(package_bin(&two, exe), None);
        assert_eq!(package_bin(&json!({}), exe), None);
    }

    #[test]
    fn a_windows_drive_path_loses_its_verbatim_prefix() {
        assert_eq!(
            plain_windows(r"\\?\D:\a\atlas\adapters\python\testdata\fixture"),
            Some(r"D:\a\atlas\adapters\python\testdata\fixture")
        );
        assert_eq!(plain_windows(r"\\?\C:\"), Some(r"C:\"));
        assert_eq!(
            plain_windows(r"\\?\c:\Users\me\com10"),
            Some(r"c:\Users\me\com10")
        );
        assert_eq!(
            plain_windows(r"\\?\C:\a\console.log"),
            Some(r"C:\a\console.log")
        );
    }

    #[test]
    fn a_path_whose_plain_form_differs_keeps_its_prefix() {
        let long = format!(r"\\?\C:\{}", "a".repeat(260));
        for p in [
            r"C:\a\b",
            r"\\?\UNC\server\share\a",
            r"\\?\Volume{0b1c2d3e-0000-0000-0000-000000000000}\a",
            r"\\?\C:\a\con",
            r"\\?\C:\a\NUL.txt",
            r"\\?\C:\a\Com1\b",
            r"\\?\C:\a\lpt²",
            r"\\?\C:\a\b.",
            r"\\?\C:\a\b \c",
            r"\\?\C:\a/b",
            long.as_str(),
        ] {
            assert_eq!(plain_windows(p), None, "{p}");
        }
    }

    #[test]
    fn plain_leaves_other_systems_paths_alone() {
        if cfg!(not(windows)) {
            let p = PathBuf::from(r"\\?\C:\a");
            assert_eq!(plain(p.clone()), p);
        }
        assert_eq!(plain(PathBuf::from("/a/b")), PathBuf::from("/a/b"));
    }
}
