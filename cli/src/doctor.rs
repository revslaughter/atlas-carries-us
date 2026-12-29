//! `acu doctor`: checks, before a run, that the machine holds the program of
//! each adapter and the tools that the adapter runs. It asks each tool for its
//! version only, so it makes no network call and installs nothing.

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

use anyhow::{bail, Result};

use crate::adapter::{self, Origin, Places};
use crate::config::{self, Language};

/// The source of the Rust adapter's toolchain module. It holds the pinned
/// nightly and its install command, so both stay in one place.
const TOOLCHAIN_SOURCE: &str = include_str!("../../adapters/rust/src/toolchain.rs");

/// The config that acu reads when `-c` names none.
const DEFAULT_CONFIG: &str = "atlas.yaml";

/// Runs a command and returns what it wrote, or `None` when it does not start
/// or it fails.
type Probe<'a> = dyn Fn(Command) -> Option<String> + 'a;

/// What one check asks of the machine.
struct Machine<'a> {
    /// The folders of the `PATH`.
    path: Option<OsString>,
    /// The `acu` program, or a symbolic link to it.
    exe: Option<PathBuf>,
    /// The folder of the adapters' source.
    adapters: PathBuf,
    /// Reads an environment variable.
    variable: &'a dyn Fn(&str) -> Option<String>,
    /// Runs a tool.
    probe: &'a Probe<'a>,
    /// Picks the Python commands of Windows.
    windows: bool,
}

/// The result of one check.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Finding {
    /// The adapter that the check serves.
    adapter: String,
    /// What the check found, or, after a failure, what it misses and how to
    /// install it: `Ok` or `Err`.
    result: std::result::Result<String, String>,
}

/// A tool that answers a version, and the oldest version that serves.
struct Tool<'a> {
    /// The program's name.
    name: &'a str,
    /// The arguments that make it print its version.
    args: &'a [&'a str],
    /// The text of the output line that holds the version.
    line: &'a str,
    /// The oldest major and minor version that serves.
    least: (u32, u32),
    /// How to get the tool.
    hint: &'a str,
}

/// Go, which the Go adapter runs to load packages.
const GO: Tool<'static> = Tool {
    name: "go",
    args: &["version"],
    line: "go version",
    least: (1, 24),
    hint: "install Go 1.24 or later from https://go.dev/dl/",
};

/// Node, which runs the TypeScript adapter.
const NODE: Tool<'static> = Tool {
    name: "node",
    args: &["--version"],
    line: "v",
    least: (20, 0),
    hint: "install Node 20 or later from https://nodejs.org/",
};

/// The Java runtime, which runs the Java adapter.
const JAVA: Tool<'static> = Tool {
    name: "java",
    args: &["-version"],
    line: " version \"",
    least: (25, 0),
    hint: "install a JDK 25 or later, such as from https://adoptium.net/",
};

/// The Java compiler, which shows that the Java install is a full JDK.
const JAVAC: Tool<'static> = Tool {
    name: "javac",
    args: &["-version"],
    line: "javac ",
    least: (25, 0),
    hint: "install a JDK 25 or later, such as from https://adoptium.net/",
};

/// The .NET release whose SDK the C# adapter needs. `dotnet` starts a program
/// on the major version that the program targets, never on a later one.
const DOTNET_MAJOR: u32 = 10;

/// How to get the SDK that [`DOTNET_MAJOR`] names.
const DOTNET_HINT: &str = "install the .NET 10 SDK from https://dotnet.microsoft.com/download";

/// The flag that makes the C++ adapter load libclang, print its version and
/// its file, and stop.
const LIBCLANG_FLAG: &str = "--libclang";

/// Runs `acu doctor`: prints one line for each check to standard error, and
/// fails when a needed tool or program is missing.
pub fn run(config: Option<&Path>) -> Result<()> {
    let variable = |name: &str| std::env::var(name).ok();
    let machine = Machine {
        path: std::env::var_os("PATH"),
        exe: std::env::current_exe().ok(),
        adapters: adapter::source_adapters(),
        variable: &variable,
        probe: &probe,
        windows: cfg!(windows),
    };
    let file = config.map(Path::to_path_buf).or_else(|| {
        Some(PathBuf::from(DEFAULT_CONFIG)).filter(|p| std::fs::symlink_metadata(p).is_ok())
    });
    let languages = match &file {
        Some(f) => Some(config::load(f)?.config.languages),
        None => None,
    };
    let (lines, failed) = report(&machine, languages.as_deref());
    for line in lines {
        eprintln!("{line}");
    }
    if failed > 0 {
        bail!("{failed} needed checks failed; install what they name, then run acu doctor again");
    }
    eprintln!("acu: every needed check passed");
    Ok(())
}

/// Runs a tool for its version. It forbids Go and rustup to download a
/// toolchain.
fn probe(mut command: Command) -> Option<String> {
    let out = command
        .env("GOTOOLCHAIN", "local")
        .env("RUSTUP_AUTO_INSTALL", "0")
        .stdin(Stdio::null())
        .output()
        .ok()?;
    out.status.success().then(|| {
        format!(
            "{}\n{}",
            String::from_utf8_lossy(&out.stdout),
            String::from_utf8_lossy(&out.stderr)
        )
    })
}

/// Runs a tool with arguments through the machine's probe.
fn ask(machine: &Machine, program: &Path, args: &[&str]) -> Option<String> {
    let mut command = Command::new(program);
    command.args(args);
    (machine.probe)(command)
}

/// Runs every check and returns the lines to print and the count of needed
/// checks that failed. With no config (`None`) it checks each adapter of this
/// repository and marks each as optional, so none of them counts.
fn report(machine: &Machine, languages: Option<&[Language]>) -> (Vec<String>, usize) {
    let optional = languages.is_none();
    let every: Vec<Language>;
    let languages = match languages {
        Some(l) => l,
        None => {
            every = adapter::names().map(bare_language).collect();
            &every
        }
    };
    // A monorepo may name one adapter in several entries.
    let entries: BTreeMap<_, _> = languages
        .iter()
        .map(|l| ((l.adapter.clone(), l.command.clone()), l))
        .collect();
    let mut findings: Vec<Finding> = Vec::new();
    for lang in entries.values() {
        for f in check(machine, lang) {
            if !findings.contains(&f) {
                findings.push(f);
            }
        }
    }
    let mut lines = Vec::new();
    if optional {
        lines.push(format!(
            "acu: found no {DEFAULT_CONFIG}, so every adapter is optional; pass -c to check one project"
        ));
    }
    let mark = if optional { " (optional)" } else { "" };
    let mut failed = 0;
    for f in &findings {
        let (word, text) = match &f.result {
            Ok(t) => ("ok", t),
            Err(t) => {
                failed += usize::from(!optional);
                ("missing", t)
            }
        };
        lines.push(format!("acu: {word}{mark}: {}: {text}", f.adapter));
    }
    (lines, failed)
}

/// Returns a language entry that names an adapter and nothing else.
fn bare_language(adapter: &str) -> Language {
    Language {
        adapter: adapter.to_string(),
        root: None,
        command: None,
        include: Vec::new(),
        exclude: Vec::new(),
        tests: Vec::new(),
        options: None,
    }
}

/// Checks the program of one language entry, then the tools of its adapter.
fn check(machine: &Machine, lang: &Language) -> Vec<Finding> {
    let places = Places {
        variable: (machine.variable)(&adapter::variable_name(&lang.adapter)),
        path: machine.path.clone(),
        exe: machine.exe.clone(),
        adapters: machine.adapters.clone(),
    };
    let found = adapter::locate(lang, &places);
    let program = match &found {
        Ok((command, origin)) => program_result(machine, lang, command, origin),
        Err(e) => {
            let beside = machine
                .exe
                .as_deref()
                .and_then(adapter::exe_dir)
                .map(|d| format!("; a release puts it beside acu in {}", d.display()))
                .unwrap_or_default();
            Err(format!("{e:#}{beside}"))
        }
    };
    let found = found.ok();
    let mut results = vec![program];
    match lang.adapter.as_str() {
        "go" => results.push(versioned(machine, &GO)),
        "typescript" => results.push(node(machine, found.as_ref())),
        "python" => results.push(python(machine, &lang.adapter, found.as_ref())),
        "java" => results.extend(java(machine, found.as_ref())),
        "rust" => results.push(rust(machine)),
        "csharp" => results.push(csharp(machine, found.as_ref())),
        "clang" => {
            let python = python(machine, &lang.adapter, found.as_ref());
            // The adapter looks for libclang itself, so it cannot answer
            // without its Python.
            let library = python.is_ok().then(|| found.map(|f| libclang(machine, f)));
            results.push(python);
            results.extend(library.flatten());
        }
        // The Luau adapter is one program that needs no tool.
        "luau" => {}
        other => results.push(Ok(format!(
            "acu doctor checks no tool of the {other} adapter; read docs/install.md for its needs"
        ))),
    }
    results
        .into_iter()
        .map(|result| Finding {
            adapter: lang.adapter.clone(),
            result,
        })
        .collect()
}

/// Says where the program of an adapter is, or why it cannot start.
fn program_result(
    machine: &Machine,
    lang: &Language,
    command: &Command,
    origin: &Origin,
) -> std::result::Result<String, String> {
    let exe = adapter::program_name(&lang.adapter);
    let program = command.get_program().to_string_lossy().into_owned();
    let (from, next) = match origin {
        Origin::Path => return Ok(format!("{exe} is on the PATH")),
        Origin::Beside(dir) => return Ok(format!("{exe} sits beside acu in {}", dir.display())),
        Origin::Config => (
            "the command in atlas.yaml".to_string(),
            "install it, or correct `command`".to_string(),
        ),
        Origin::Variable => {
            let var = adapter::variable_name(&lang.adapter);
            let next = format!("install it, or correct {var}");
            (var, next)
        }
        Origin::Source(dir) => (
            format!("the source in {}", dir.display()),
            format!("install it, or put {exe} beside acu"),
        ),
    };
    match find_program(machine, &program) {
        Some(_) => Ok(format!("{from} runs the adapter with {program}")),
        None => Err(format!("{from} runs {program}, which is not there; {next}")),
    }
}

/// Returns the file of a program: a path as it stands, or a name on the
/// `PATH`.
fn find_program(machine: &Machine, program: &str) -> Option<PathBuf> {
    let path = Path::new(program);
    if path.components().count() > 1 {
        return file_or_exe(path);
    }
    adapter::find_on(machine.path.as_deref(), program)
}

/// Returns `path` when it is a file, else the same name with `.exe` when that
/// is a file.
fn file_or_exe(path: &Path) -> Option<PathBuf> {
    [path.to_path_buf(), adapter::with_exe(path)]
        .into_iter()
        .find(|p| p.is_file())
}

/// Returns the program of the command of an override, from `command` or from
/// the variable, when that program is `name`.
fn override_program(found: Option<&(Command, Origin)>, name: &str) -> Option<String> {
    let Some((command, Origin::Config | Origin::Variable)) = found else {
        return None;
    };
    let program = command.get_program().to_string_lossy().into_owned();
    let stem = Path::new(&program).file_stem()?.to_ascii_lowercase();
    (stem == name).then_some(program)
}

/// Checks Node: the one that the command of an override names, else the one on
/// the `PATH`.
fn node(
    machine: &Machine,
    found: Option<&(Command, Origin)>,
) -> std::result::Result<String, String> {
    let Some(program) = override_program(found, NODE.name) else {
        return versioned(machine, &NODE);
    };
    let Some(file) = find_program(machine, &program) else {
        return Err(format!("{program} is not there; {}", NODE.hint));
    };
    judge(machine, &NODE, &file, NODE.args, &program)
}

/// Checks `java` and `javac`. When the command of an override names a `java`,
/// it checks that file and the `javac` beside it, else both of the `PATH`.
fn java(
    machine: &Machine,
    found: Option<&(Command, Origin)>,
) -> Vec<std::result::Result<String, String>> {
    let Some(program) = override_program(found, JAVA.name) else {
        return vec![versioned(machine, &JAVA), versioned(machine, &JAVAC)];
    };
    let Some(file) = find_program(machine, &program) else {
        return vec![Err(format!("{program} is not there; {}", JAVA.hint))];
    };
    // A link to `java` alone has its `javac` beside the link's target.
    let javac = [Some(file.clone()), file.canonicalize().ok()]
        .into_iter()
        .flatten()
        .find_map(|f| file_or_exe(&f.with_file_name(JAVAC.name)));
    let compiler = match javac {
        Some(c) => judge(machine, &JAVAC, &c, JAVAC.args, &c.to_string_lossy()),
        None => Err(format!("javac is not beside {program}; {}", JAVAC.hint)),
    };
    vec![judge(machine, &JAVA, &file, JAVA.args, &program), compiler]
}

/// Returns the major and minor version in the first line of `output` that
/// holds `line`, and the version's whole text.
fn version(output: &str, line: &str) -> Option<((u32, u32), String)> {
    let text = output.lines().find(|l| l.contains(line))?;
    let text = &text[text.find(|c: char| c.is_ascii_digit())?..];
    let end = text
        .find(|c: char| !c.is_ascii_digit() && c != '.')
        .unwrap_or(text.len());
    let whole = text[..end].trim_end_matches('.');
    let mut parts = whole.split('.').map(str::parse::<u32>);
    let major = parts.next()?.ok()?;
    let minor = parts.next().and_then(|p| p.ok()).unwrap_or(0);
    Some(((major, minor), whole.to_string()))
}

/// Checks that a tool is on the `PATH` in a version that serves.
fn versioned(machine: &Machine, tool: &Tool) -> std::result::Result<String, String> {
    let name = tool.name;
    let Some(file) = adapter::find_on(machine.path.as_deref(), name) else {
        return Err(format!("{name} is not on the PATH; {}", tool.hint));
    };
    judge(machine, tool, &file, tool.args, name)
}

/// Asks a program for its version and compares it with the tool's least one.
/// `name` is what the messages call the program.
fn judge(
    machine: &Machine,
    tool: &Tool,
    file: &Path,
    args: &[&str],
    name: &str,
) -> std::result::Result<String, String> {
    let Some((found, whole)) = ask(machine, file, args).and_then(|o| version(&o, tool.line)) else {
        return Err(format!("{name} gives no version; {}", tool.hint));
    };
    if found < tool.least {
        return Err(format!("{name} {whole} is too old; {}", tool.hint));
    }
    Ok(format!("{name} {whole}"))
}

/// Checks that `dotnet` holds an SDK of the release that the C# adapter
/// needs. The adapter reads the SDK's reference packs, so a runtime alone does
/// not serve. When the command of an override names a `dotnet`, it asks that
/// one, else the one on the `PATH`.
fn csharp(
    machine: &Machine,
    found: Option<&(Command, Origin)>,
) -> std::result::Result<String, String> {
    let named = override_program(found, "dotnet");
    let name = named.as_deref().unwrap_or("dotnet");
    let Some(file) = find_program(machine, name) else {
        let place = if named.is_some() {
            "there"
        } else {
            "on the PATH"
        };
        return Err(format!("{name} is not {place}; {DOTNET_HINT}"));
    };
    // Each line holds one SDK, such as `10.0.404 [/usr/share/dotnet/sdk]`.
    let Some(output) = ask(machine, &file, &["--list-sdks"]) else {
        return Err(format!("{name} lists no SDKs; {DOTNET_HINT}"));
    };
    let sdks: Vec<((u32, u32), String)> = output
        .lines()
        .filter_map(|line| version(line, " ["))
        .collect();
    if let Some((_, whole)) = sdks.iter().rfind(|(v, _)| v.0 == DOTNET_MAJOR) {
        return Ok(format!("{name} with the SDK {whole}"));
    }
    let held: Vec<&str> = sdks.iter().map(|(_, whole)| whole.as_str()).collect();
    Err(if held.is_empty() {
        format!("{name} holds no SDK; {DOTNET_HINT}")
    } else {
        format!(
            "{name} holds the SDK {} but none of .NET {DOTNET_MAJOR}; {DOTNET_HINT}",
            held.join(", ")
        )
    })
}

/// Asks the C++ adapter which libclang it loads. The adapter knows the places
/// to look and the oldest LLVM that serves, so acu repeats neither. acu does
/// not start the command that atlas.yaml gives, because the config may come
/// with code that nobody has checked.
fn libclang(
    machine: &Machine,
    (mut command, origin): (Command, Origin),
) -> std::result::Result<String, String> {
    if origin == Origin::Config {
        return Ok(format!(
            "acu doctor does not start the adapter with the command of atlas.yaml, so it does \
             not check libclang; run that command with {LIBCLANG_FLAG}"
        ));
    }
    command.arg(LIBCLANG_FLAG);
    let output = (machine.probe)(command).unwrap_or_default();
    match output.lines().map(str::trim).find(|l| !l.is_empty()) {
        Some(line) => Ok(format!("libclang: {line}")),
        None => Err(
            "the adapter finds no libclang of LLVM 17 or later; install LLVM from \
             https://releases.llvm.org/ or your system's packages, or set ACU_LIBCLANG to the \
             library's file"
                .to_string(),
        ),
    }
}

/// Checks the Python that runs the Python or the C++ adapter: the one that
/// the command of an override names, else the one that acu or the adapter's
/// launcher runs.
fn python(
    machine: &Machine,
    adapter: &str,
    found: Option<&(Command, Origin)>,
) -> std::result::Result<String, String> {
    let hint = format!(
        "install Python 3.12 or later from https://www.python.org/downloads/, or set {}",
        adapter::variable_name(adapter)
    );
    let tool = Tool {
        name: "python3",
        args: &["--version"],
        line: "Python ",
        least: (3, 12),
        hint: &hint,
    };
    if let Some((command, Origin::Config | Origin::Variable)) = found {
        let program = command.get_program().to_string_lossy();
        let stem = Path::new(program.as_ref())
            .file_stem()
            .map(|s| s.to_string_lossy().to_ascii_lowercase())
            .unwrap_or_default();
        if stem == "py" || stem.starts_with("python") {
            let Some(file) = find_program(machine, &program) else {
                return Err(format!("{program} is not there; {}", tool.hint));
            };
            // `py -3.13` picks a version; keep such a flag.
            let flag = command
                .get_args()
                .next()
                .and_then(|a| a.to_str())
                .filter(|a| stem == "py" && a.starts_with('-'));
            let mut args: Vec<&str> = flag.into_iter().collect();
            args.extend(tool.args);
            return judge(machine, &tool, &file, &args, &program);
        }
    }
    // A zip application or a folder beside acu, and any launch on Windows,
    // takes the first Python of acu's order; elsewhere the adapter runs
    // `python3`.
    let packed = found.is_some_and(|(c, origin)| {
        matches!(origin, Origin::Beside(_)) && c.get_args().next().is_some()
    });
    let order: &[&[&str]] = if packed || machine.windows {
        adapter::python_order(machine.windows)
    } else {
        &[&["python3"]]
    };
    for candidate in order {
        if let Some(file) = adapter::find_on(machine.path.as_deref(), candidate[0]) {
            let mut args = candidate[1..].to_vec();
            args.extend(tool.args);
            return judge(machine, &tool, &file, &args, candidate[0]);
        }
    }
    let names: Vec<&str> = order.iter().map(|c| c[0]).collect();
    Err(format!(
        "{} is not on the PATH; {}",
        names.join(" or "),
        tool.hint
    ))
}

/// Returns the value of the nightly constant in the toolchain module.
fn nightly() -> &'static str {
    TOOLCHAIN_SOURCE
        .split_once("pub const NIGHTLY: &str = \"")
        .and_then(|(_, rest)| rest.split_once('"'))
        .map_or("nightly", |(value, _)| value)
}

/// Returns the command that installs the pinned nightly, from the format text
/// of the toolchain module's `install_hint`.
fn install_hint() -> String {
    let start = "\"rustup toolchain install {toolchain}";
    TOOLCHAIN_SOURCE
        .find(start)
        .and_then(|at| TOOLCHAIN_SOURCE[at + 1..].split_once('"'))
        .map_or_else(String::new, |(text, _)| {
            text.replace("{toolchain}", nightly())
        })
}

/// Checks that rustup holds the pinned nightly with `rust-src` and
/// `rust-analyzer`. It lists what is installed and installs nothing.
fn rust(machine: &Machine) -> std::result::Result<String, String> {
    let nightly = nightly();
    let hint = format!("run `{}`", install_hint());
    let Some(rustup) = adapter::find_on(machine.path.as_deref(), "rustup") else {
        return Err(format!(
            "rustup is not on the PATH; install it from https://rustup.rs/, then {hint}"
        ));
    };
    let toolchains = ask(machine, &rustup, &["toolchain", "list"]).unwrap_or_default();
    let installed = toolchains
        .lines()
        .filter_map(|l| l.split_whitespace().next())
        .any(|t| t == nightly || t.starts_with(&format!("{nightly}-")));
    if !installed {
        return Err(format!("the toolchain {nightly} is not installed; {hint}"));
    }
    let components = ask(
        machine,
        &rustup,
        &["component", "list", "--installed", "--toolchain", nightly],
    )
    .unwrap_or_default();
    let lacking: Vec<&str> = ["rust-analyzer", "rust-src"]
        .into_iter()
        .filter(|want| !components.lines().any(|l| l.trim().starts_with(want)))
        .collect();
    if !lacking.is_empty() {
        return Err(format!(
            "the toolchain {nightly} lacks {}; {hint}",
            lacking.join(" and ")
        ));
    }
    Ok(format!("{nightly} with rust-src and rust-analyzer"))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A fake machine: a folder for the `PATH`, a folder for acu, and the
    /// answers of the fake tools.
    struct Fake {
        /// The folder that holds all the fake files.
        dir: tempfile::TempDir,
        /// What each tool prints, keyed by its name and arguments.
        answers: BTreeMap<String, String>,
        /// The environment variables.
        variables: BTreeMap<String, String>,
        /// Picks the Python commands of Windows.
        windows: bool,
    }

    impl Fake {
        /// Makes a machine with empty `bin` and `acu` folders.
        fn new() -> Fake {
            let dir = tempfile::tempdir().unwrap();
            for sub in ["bin", "acu"] {
                std::fs::create_dir(dir.path().join(sub)).unwrap();
            }
            std::fs::write(dir.path().join("acu/acu"), "").unwrap();
            Fake {
                dir,
                answers: BTreeMap::new(),
                variables: BTreeMap::new(),
                windows: false,
            }
        }

        /// Puts a tool on the `PATH` that prints `output` for `args`.
        fn tool(mut self, name: &str, args: &str, output: &str) -> Fake {
            std::fs::write(self.dir.path().join("bin").join(name), "").unwrap();
            self.answers
                .insert(format!("{name} {args}"), output.to_string());
            self
        }

        /// Puts a tool in `folder`, off the `PATH`, that prints `output` for
        /// `args`, and returns its path.
        fn tool_in(&mut self, folder: &str, name: &str, args: &str, output: &str) -> String {
            let folder = self.dir.path().join(folder);
            std::fs::create_dir_all(&folder).unwrap();
            let file = folder.join(name);
            std::fs::write(&file, "").unwrap();
            let file = file.display().to_string();
            self.answers
                .insert(format!("{file} {args}"), output.to_string());
            file
        }

        /// Puts a program beside acu.
        fn beside(self, name: &str) -> Fake {
            std::fs::write(self.dir.path().join("acu").join(name), "").unwrap();
            self
        }

        /// Sets an environment variable.
        fn set(mut self, name: &str, value: &str) -> Fake {
            self.variables.insert(name.to_string(), value.to_string());
            self
        }

        /// Runs the report for the adapters, or for none as without a config,
        /// and returns its text and count of failures.
        fn report(&self, adapters: Option<&[&str]>) -> (String, usize) {
            let languages: Option<Vec<Language>> =
                adapters.map(|a| a.iter().map(|n| bare_language(n)).collect());
            self.report_on(languages.as_deref())
        }

        /// Runs the report for the language entries.
        fn report_on(&self, languages: Option<&[Language]>) -> (String, usize) {
            let variable = |n: &str| self.variables.get(n).cloned();
            let probe = |command: Command| {
                let p = Path::new(command.get_program());
                let name = p.file_name()?.to_str()?;
                let args: Vec<_> = command.get_args().map(|a| a.to_string_lossy()).collect();
                let args = args.join(" ");
                self.answers
                    .get(&format!("{} {args}", p.display()))
                    .or_else(|| self.answers.get(&format!("{name} {args}")))
                    .cloned()
            };
            let machine = Machine {
                path: Some(self.dir.path().join("bin").into_os_string()),
                exe: Some(self.dir.path().join("acu/acu")),
                adapters: self.dir.path().join("no-source"),
                variable: &variable,
                probe: &probe,
                windows: self.windows,
            };
            let (lines, failed) = report(&machine, languages);
            (lines.join("\n"), failed)
        }
    }

    /// Asserts that the adapter fails one check, with `text` in the report.
    fn fails(fake: &Fake, adapter: &str, text: &str) {
        let (out, failed) = fake.report(Some(&[adapter]));
        assert_eq!(failed, 1, "{out}");
        assert!(out.contains(text), "{out}");
    }

    /// The `toolchain list` line of the pinned nightly.
    fn listed() -> String {
        format!("{}-x86_64-unknown-linux-gnu (default)\n", nightly())
    }

    /// The `component list` arguments for the pinned nightly.
    fn components() -> String {
        format!("component list --installed --toolchain {}", nightly())
    }

    #[test]
    fn a_typescript_project_needs_node_alone() {
        let fake =
            Fake::new()
                .beside("acu-adapter-typescript")
                .tool("node", "--version", "v20.0.0\n");
        let (out, failed) = fake.report(Some(&["typescript"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("acu: ok: typescript: node 20.0.0"), "{out}");
        assert!(out.lines().all(|l| l.starts_with("acu: ")), "{out}");
    }

    #[test]
    fn node_that_is_missing_or_old_fails() {
        let fake = Fake::new().beside("acu-adapter-typescript");
        fails(
            &fake,
            "typescript",
            "node is not on the PATH; install Node 20",
        );
        let fake = fake.tool("node", "--version", "v18.19.1\n");
        fails(&fake, "typescript", "node 18.19.1 is too old");
    }

    #[test]
    fn go_that_is_missing_or_old_fails() {
        let fake = Fake::new().beside("acu-adapter-go");
        fails(&fake, "go", "go is not on the PATH");
        let fake = fake.tool("go", "version", "go version go1.23.4 linux/amd64\n");
        fails(&fake, "go", "go 1.23.4 is too old");
        let fake = fake.tool("go", "version", "go version go1.24 linux/amd64\n");
        assert_eq!(fake.report(Some(&["go"])).1, 0);
    }

    #[test]
    fn a_tool_that_gives_no_version_fails() {
        let fake = Fake::new().beside("acu-adapter-go").tool("go", "other", "");
        fails(&fake, "go", "go gives no version");
    }

    #[test]
    fn python_that_is_missing_or_old_fails() {
        let fake = Fake::new().beside("acu-adapter-python");
        fails(&fake, "python", "python3 is not on the PATH");
        let fake = fake.tool("python3", "--version", "Python 3.11.9\n");
        fails(&fake, "python", "python3 3.11.9 is too old");
    }

    #[test]
    fn windows_asks_the_py_launcher_first() {
        let mut fake = Fake::new().beside("acu-adapter-python.pyz").tool(
            "py",
            "-3 --version",
            "Python 3.13.1\n",
        );
        fake.windows = true;
        let (out, failed) = fake.report(Some(&["python"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("py 3.13.1"), "{out}");
    }

    #[test]
    fn the_python_of_the_variable_is_the_one_checked() {
        let fake = Fake::new()
            .tool("python3.13", "--version", "Python 3.13.2\n")
            .set("ACU_ADAPTER_PYTHON", "python3.13 /x/adapter.pyz");
        let (out, failed) = fake.report(Some(&["python"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("python3.13 3.13.2"), "{out}");
        let fake = fake.set("ACU_ADAPTER_PYTHON", "python3.9 /x/adapter.pyz");
        let (out, failed) = fake.report(Some(&["python"]));
        // The program line and the Python line both fail.
        assert_eq!(failed, 2, "{out}");
        assert!(out.contains("python3.9 is not there"), "{out}");
    }

    #[test]
    fn java_needs_a_full_jdk_25() {
        let fake = Fake::new().beside("acu-adapter-java").tool(
            "java",
            "-version",
            "Picked up JAVA_TOOL_OPTIONS: -Dx=1\nopenjdk version \"25\" 2025-09-16\n",
        );
        fails(&fake, "java", "javac is not on the PATH");
        let fake = fake.tool("javac", "-version", "javac 25.0.1\n");
        assert_eq!(fake.report(Some(&["java"])).1, 0);
        let fake = fake.tool("java", "-version", "openjdk version \"21.0.2\"\n");
        fails(&fake, "java", "java 21.0.2 is too old");
    }

    #[test]
    fn the_java_of_an_override_is_the_one_checked() {
        let mut fake = Fake::new()
            .tool("java", "-version", "openjdk version \"21.0.2\"\n")
            .tool("javac", "-version", "javac 21.0.2\n");
        let java = fake.tool_in(
            "jdk25",
            "java",
            "-version",
            "openjdk version \"25\" 2025-09-16\n",
        );
        let mut lang = bare_language("java");
        lang.command = Some(vec![java.clone(), "-jar".into(), "a.jar".into()]);
        let (out, failed) = fake.report_on(Some(std::slice::from_ref(&lang)));
        assert_eq!(failed, 1, "{out}");
        assert!(out.contains("javac is not beside "), "{out}");
        fake.tool_in("jdk25", "javac", "-version", "javac 25.0.1\n");
        let (out, failed) = fake.report_on(Some(&[lang]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains(&format!("{java} 25")), "{out}");
    }

    #[test]
    fn the_node_of_an_override_is_the_one_checked() {
        let mut fake = Fake::new();
        let node = fake.tool_in("node22", "node", "--version", "v22.1.0\n");
        let fake = fake.set("ACU_ADAPTER_TYPESCRIPT", &format!("{node} main.js"));
        let (out, failed) = fake.report(Some(&["typescript"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains(&format!("{node} 22.1.0")), "{out}");
    }

    #[test]
    fn a_name_with_a_dot_takes_exe_after_the_whole_name() {
        let fake = Fake::new()
            .tool("python3.13.exe", "--version", "Python 3.13.2\n")
            .set("ACU_ADAPTER_PYTHON", "python3.13 /x/adapter.pyz");
        let (out, failed) = fake.report(Some(&["python"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("python3.13 3.13.2"), "{out}");
        // A path takes `.exe` the same way.
        let file = fake.dir.path().join("bin/python3.13");
        let fake = fake.set("ACU_ADAPTER_PYTHON", &file.display().to_string());
        let (out, failed) = fake.report(Some(&["python"]));
        assert_eq!(failed, 0, "{out}");
    }

    #[test]
    fn rust_needs_rustup_the_nightly_and_its_components() {
        let fake = Fake::new().beside("acu-adapter-rust");
        fails(&fake, "rust", "rustup is not on the PATH");
        let fake = fake.tool("rustup", "toolchain list", "stable-x86_64 (default)\n");
        fails(
            &fake,
            "rust",
            "is not installed; run `rustup toolchain install nightly-",
        );
        let fake = fake.tool("rustup", "toolchain list", &listed()).tool(
            "rustup",
            &components(),
            "cargo-x86_64-unknown-linux-gnu\nrust-src\n",
        );
        fails(&fake, "rust", "lacks rust-analyzer; run `rustup");
        let fake = fake.tool(
            "rustup",
            &components(),
            "rust-analyzer-x86_64-unknown-linux-gnu\nrust-src\n",
        );
        let (out, failed) = fake.report(Some(&["rust"]));
        assert_eq!(failed, 0, "{out}");
    }

    #[test]
    fn the_nightly_and_its_hint_come_from_the_toolchain_module() {
        assert!(nightly().starts_with("nightly-2"), "{}", nightly());
        assert_eq!(
            install_hint(),
            format!(
                "rustup toolchain install {} --profile minimal --component rust-src,rust-analyzer",
                nightly()
            )
        );
    }

    /// Puts the C# adapter's folder beside acu.
    fn with_csharp(fake: &Fake) {
        let folder = fake.dir.path().join("acu/acu-adapter-csharp");
        std::fs::create_dir(&folder).unwrap();
        std::fs::write(folder.join("acu-adapter-csharp.dll"), "").unwrap();
    }

    #[test]
    fn dotnet_that_is_missing_fails() {
        let fake = Fake::new();
        with_csharp(&fake);
        fails(
            &fake,
            "csharp",
            "dotnet is not on the PATH; install the .NET 10 SDK",
        );
    }

    #[test]
    fn dotnet_that_gives_no_list_fails() {
        let fake = Fake::new().tool("dotnet", "other", "");
        with_csharp(&fake);
        fails(&fake, "csharp", "dotnet lists no SDKs");
    }

    #[test]
    fn a_dotnet_runtime_without_an_sdk_fails() {
        let fake = Fake::new().tool("dotnet", "--list-sdks", "\n");
        with_csharp(&fake);
        fails(&fake, "csharp", "dotnet holds no SDK; install the .NET 10");
    }

    #[test]
    fn dotnet_with_sdks_of_other_releases_alone_fails() {
        let fake = Fake::new().tool(
            "dotnet",
            "--list-sdks",
            "8.0.404 [/x/sdk]\n11.0.100 [/x/sdk]\n",
        );
        with_csharp(&fake);
        fails(
            &fake,
            "csharp",
            "dotnet holds the SDK 8.0.404, 11.0.100 but none of .NET 10",
        );
    }

    #[test]
    fn one_sdk_of_net_10_among_others_serves() {
        let fake = Fake::new().tool(
            "dotnet",
            "--list-sdks",
            "8.0.404 [/x/sdk]\n10.0.404 [/x/sdk]\n11.0.100 [/x/sdk]\n",
        );
        with_csharp(&fake);
        let (out, failed) = fake.report(Some(&["csharp"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("dotnet with the SDK 10.0.404"), "{out}");
    }

    #[test]
    fn the_dotnet_of_an_override_is_the_one_checked() {
        let mut fake = Fake::new().tool("dotnet", "--list-sdks", "8.0.404 [/x/sdk]\n");
        let dotnet = fake.tool_in("net10", "dotnet", "--list-sdks", "10.0.404 [/y/sdk]\n");
        let fake = fake.set("ACU_ADAPTER_CSHARP", &format!("{dotnet} a.dll"));
        let (out, failed) = fake.report(Some(&["csharp"]));
        assert_eq!(failed, 0, "{out}");
        assert!(
            out.contains(&format!("{dotnet} with the SDK 10.0.404")),
            "{out}"
        );
        let fake = fake.set("ACU_ADAPTER_CSHARP", "/no/dotnet a.dll");
        let (out, failed) = fake.report(Some(&["csharp"]));
        // The program line and the .NET line both fail.
        assert_eq!(failed, 2, "{out}");
        assert!(out.contains("/no/dotnet is not there; install"), "{out}");
    }

    /// Puts the C++ adapter's folder beside acu, and returns the arguments
    /// with which acu asks it for libclang.
    fn with_clang(fake: &Fake) -> String {
        let folder = fake.dir.path().join("acu/acu-adapter-clang");
        std::fs::create_dir(&folder).unwrap();
        std::fs::write(folder.join("__main__.py"), "").unwrap();
        // acu starts the adapter from the folder of the real program.
        let acu = adapter::exe_dir(&fake.dir.path().join("acu/acu")).unwrap();
        format!("{} --libclang", acu.join("acu-adapter-clang").display())
    }

    #[test]
    fn the_python_of_the_cpp_adapter_that_is_missing_or_old_fails() {
        let fake = Fake::new();
        with_clang(&fake);
        // Without its Python the adapter cannot look for libclang, so the
        // report holds this one failure.
        fails(&fake, "clang", "python is not on the PATH; install Python");
        fails(&fake, "clang", "or set ACU_ADAPTER_CLANG");
        let fake = fake.tool("python3", "--version", "Python 3.11.9\n");
        fails(&fake, "clang", "python3 3.11.9 is too old");
    }

    // The fake answers for `python3`, which acu starts by default on Linux
    // and macOS alone.
    #[cfg(unix)]
    #[test]
    fn libclang_that_is_missing_fails() {
        let fake = Fake::new().tool("python3", "--version", "Python 3.13.2\n");
        let args = with_clang(&fake);
        fails(&fake, "clang", "finds no libclang of LLVM 17 or later");
        fails(&fake, "clang", "set ACU_LIBCLANG");
        let fake = fake.tool("python3", &args, "clang version 22.1.8 in /x/libclang.so\n");
        let (out, failed) = fake.report(Some(&["clang"]));
        assert_eq!(failed, 0, "{out}");
        assert!(
            out.contains("acu: ok: clang: libclang: clang version 22.1.8 in /x/libclang.so"),
            "{out}"
        );
    }

    #[test]
    fn libclang_is_asked_of_a_launcher_on_the_path() {
        let fake = Fake::new()
            .tool("python3", "--version", "Python 3.13.2\n")
            .tool("acu-adapter-clang", "--libclang", "clang version 18\n");
        let (out, failed) = fake.report(Some(&["clang"]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("libclang: clang version 18"), "{out}");
    }

    #[test]
    fn a_command_of_the_config_never_runs_for_libclang() {
        let fake = Fake::new()
            .tool("python3", "--version", "Python 3.13.2\n")
            .tool("wrapper", "--libclang", "ran");
        let mut lang = bare_language("clang");
        lang.command = Some(vec!["wrapper".to_string()]);
        let (out, failed) = fake.report_on(Some(&[lang]));
        assert_eq!(failed, 0, "{out}");
        assert!(out.contains("does not check libclang"), "{out}");
        assert!(!out.contains("libclang: ran"), "{out}");
    }

    #[test]
    fn luau_needs_its_program_alone() {
        let fake = Fake::new().beside("acu-adapter-luau");
        let (out, failed) = fake.report(Some(&["luau"]));
        assert_eq!((out.lines().count(), failed), (1, 0), "{out}");
    }

    #[test]
    fn a_missing_adapter_program_fails() {
        let fake = Fake::new();
        fails(&fake, "luau", "no program runs the luau adapter");
        fails(&fake, "luau", "beside acu in ");
    }

    #[test]
    fn a_broken_package_beside_acu_fails() {
        let fake = Fake::new().tool("node", "--version", "v22.1.0\n");
        std::fs::create_dir(fake.dir.path().join("acu/acu-adapter-typescript")).unwrap();
        fails(&fake, "typescript", "holds no package.json");
    }

    #[test]
    fn a_command_that_names_no_program_fails() {
        let mut lang = bare_language("luau");
        lang.command = Some(vec!["no-such-program".to_string()]);
        let (out, failed) = Fake::new().report_on(Some(&[lang]));
        assert_eq!(failed, 1, "{out}");
        assert!(out.contains("correct `command`"), "{out}");
    }

    #[cfg(unix)]
    #[test]
    fn a_link_to_acu_finds_the_adapter_beside_the_real_program() {
        let fake = Fake::new().beside("acu-adapter-luau");
        // acu runs from a link in another folder, with no adapter there.
        let link = fake.dir.path().join("bin/acu");
        std::os::unix::fs::symlink(fake.dir.path().join("acu/acu"), &link).unwrap();
        let places = Places {
            variable: None,
            path: None,
            exe: Some(link),
            adapters: fake.dir.path().join("no-source"),
        };
        let (_, origin) = adapter::locate(&bare_language("luau"), &places).unwrap();
        let real = fake.dir.path().join("acu").canonicalize().unwrap();
        assert_eq!(origin, Origin::Beside(real));
    }

    #[test]
    fn without_a_config_every_adapter_is_optional() {
        let (out, failed) = Fake::new().report(None);
        assert_eq!(failed, 0, "{out}");
        for name in adapter::names() {
            assert!(
                out.contains(&format!("acu: missing (optional): {name}: ")),
                "{out}"
            );
        }
    }

    #[test]
    fn two_entries_of_one_adapter_report_once() {
        let fake = Fake::new().beside("acu-adapter-luau");
        let (out, _) = fake.report(Some(&["luau", "luau"]));
        assert_eq!(out.lines().count(), 1, "{out}");
    }
}
