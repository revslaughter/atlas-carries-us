//! acu: the Atlas Carries Us command.
//!
//! 1. `acu extract` runs the language adapters, merges their output, applies
//!    atlas.yaml, checks the result and writes atlas.json.
//! 2. `acu build` writes a static site: the viewer plus the data.
//! 3. `acu serve` runs the viewer locally, with an MCP server at `/mcp`.
//! 4. `acu mcp` runs the same MCP server over standard input and output; in
//!    a folder without atlas.yaml it detects the languages itself.
//! 5. `acu check` reports config and data problems without writing anything.
//! 6. `acu studio` serves the viewer with a setup screen and an editor: pick
//!    a folder or clone a repository, write atlas.yaml, extract, and edit
//!    the regions and the tour in the browser.
//! 7. `acu agent-snippet` prints the text that points a coding agent at
//!    `acu mcp`.
//! 8. `acu cache clean` deletes the adapter output that `acu mcp`,
//!    `acu serve -c` and `acu extract --cache` keep for a fast start.
//! 9. `acu doctor` checks that the tools and the adapter programs that the
//!    config's languages need are there.

mod adapter;
mod assemble;
mod cache;
mod config;
mod doctor;
mod mcp;
mod secret;
mod site;
mod studio;

use std::net::SocketAddr;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use anyhow::{bail, Context, Result};
use clap::{Args, Parser, Subcommand};
use serde_json::Value;

/// The command line of acu.
#[derive(Parser)]
#[command(
    name = "acu",
    version,
    about = "Turn a code base and its doc comments into an interactive map."
)]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

/// The things acu does.
#[derive(Subcommand)]
enum Cmd {
    /// Run the adapters and write atlas.json.
    Extract {
        #[command(flatten)]
        input: ConfigArg,
        /// Output file.
        #[arg(long, short, default_value = "atlas.json")]
        out: PathBuf,
        /// Indent the JSON.
        #[arg(long)]
        pretty: bool,
        /// Store each adapter's output in acu's cache folder, so that a
        /// later `acu mcp` or `acu serve -c` starts at once. This run
        /// always runs the adapters.
        #[arg(long)]
        cache: bool,
    },
    /// Delete the adapter output that acu keeps in its cache folder.
    Cache {
        #[command(subcommand)]
        action: CacheCmd,
    },
    /// Write a static site (viewer and data) to a folder.
    Build {
        #[command(flatten)]
        input: Input,
        /// Output folder.
        #[arg(long, short, default_value = "site")]
        out: PathBuf,
    },
    /// Serve the viewer on this computer, with an MCP server at /mcp.
    Serve {
        #[command(flatten)]
        input: Input,
        /// Address to listen on.
        #[arg(long, default_value = "127.0.0.1:4321")]
        addr: SocketAddr,
        #[command(flatten)]
        mcp: McpArgs,
        /// Let the MCP write tools work on an address that other computers
        /// can reach. Without it, they work on a loopback address only.
        #[arg(long)]
        allow_remote_writes: bool,
        /// On a loopback address, also show the map's pages and data to this
        /// forwarded name, with its port unless the browser sends none, such
        /// as myhost.example:8080. May repeat.
        #[arg(long, value_name = "NAME[:PORT]", value_parser = studio::parse_allow_host)]
        allow_host: Vec<String>,
    },
    /// Run the MCP server over standard input and output, for desktop
    /// clients. Without -c or -d it uses atlas.yaml in the project folder,
    /// or, when none exists, detects the languages and maps them in memory.
    Mcp {
        #[command(flatten)]
        input: Input,
        #[command(flatten)]
        mcp: McpArgs,
        /// In a folder without atlas.yaml, run the adapters, which run the
        /// project's own build tools. ACU_TRUST=1 does the same. Without
        /// it, the server shows the files only.
        #[arg(long)]
        trust: bool,
    },
    /// Print a paragraph for AGENTS.md or CLAUDE.md and an MCP client entry
    /// that start acu for a coding agent. Writes nothing.
    AgentSnippet {
        /// The project folder that the entry names. Default: the current
        /// folder.
        #[arg(long)]
        root: Option<PathBuf>,
    },
    /// Check the config and the data, and report problems.
    Check {
        #[command(flatten)]
        input: Input,
    },
    /// Check that the tools and the adapter programs that a run needs are
    /// there. Without atlas.yaml it checks every adapter, as optional.
    Doctor {
        /// The project config. Default: atlas.yaml, when it exists.
        #[arg(long, short)]
        config: Option<PathBuf>,
    },
    /// Set up and edit a map in the browser: pick a folder or clone a
    /// repository, extract, and edit regions and the tour.
    Studio {
        /// A project folder, or its atlas.yaml, to open at the start.
        project: Option<PathBuf>,
        /// Address to listen on; a loopback address only. Default: a free
        /// port on 127.0.0.1, which the start line names.
        #[arg(long, default_value = "127.0.0.1:0")]
        addr: SocketAddr,
        /// The folder that the folder picker shows. Default: your home folder.
        #[arg(long)]
        root: Option<PathBuf>,
        /// The folder that receives cloned repositories.
        /// Default: acu/repos in your cache folder.
        #[arg(long)]
        workspace: Option<PathBuf>,
    },
}

/// What `acu cache` does.
#[derive(Subcommand)]
enum CacheCmd {
    /// Delete the cached maps of every project, or of one.
    Clean {
        /// The project folder (the folder of its atlas.yaml) whose entries
        /// go. Default: every project.
        #[arg(long)]
        root: Option<PathBuf>,
    },
}

/// The config flag of `extract`.
#[derive(Args)]
struct ConfigArg {
    /// The project config.
    #[arg(long, short, default_value = "atlas.yaml")]
    config: PathBuf,
}

/// Where `build`, `serve`, `mcp` and `check` get the data: a config to
/// extract, or a finished atlas.json.
#[derive(Args)]
struct Input {
    /// The project config. acu runs the adapters to make the data.
    #[arg(long, short, conflicts_with = "data")]
    config: Option<PathBuf>,
    /// A finished atlas.json, used as it stands.
    #[arg(long, short)]
    data: Option<PathBuf>,
}

/// The MCP options of `serve` and `mcp`.
#[derive(Args)]
struct McpArgs {
    /// Turn off the MCP tools that write atlas.yaml.
    #[arg(long)]
    read_only: bool,
    /// With --data: the folder of the mapped repository, where read_source
    /// reads files. For `acu mcp` without -c or -d: the project folder.
    /// Default: the current folder.
    #[arg(long, conflicts_with = "config")]
    root: Option<PathBuf>,
    /// Neither read nor write acu's cache of adapter output.
    #[arg(long)]
    no_cache: bool,
}

/// Parses the command line and runs it; a failure exits with status 1.
/// First it reads `ACU_TOKEN` and removes it from acu's environment, for
/// every command, while acu runs one thread only. So no adapter, build
/// script or git that acu starts inherits the token.
fn main() {
    let token = std::env::var(secret::ENV);
    std::env::remove_var(secret::ENV);
    if let Err(e) = run(Cli::parse(), token) {
        eprintln!("acu: {e:#}");
        std::process::exit(1);
    }
}

/// Runs the command that the command line names. `token` holds what
/// `ACU_TOKEN` held at start, for `serve` and `studio`.
fn run(cli: Cli, token: Result<String, std::env::VarError>) -> Result<()> {
    match cli.cmd {
        Cmd::Extract {
            input,
            out,
            pretty,
            cache,
        } => {
            let how = if cache {
                cache::Use {
                    lookup: cache::Lookup::Never,
                    store: true,
                }
            } else {
                cache::Use::OFF
            };
            let exclude = [canonical(&input.config), canonical(&out)];
            let doc = extract(&input.config, how, &exclude)?;
            let bytes = if pretty {
                serde_json::to_vec_pretty(&doc)?
            } else {
                serde_json::to_vec(&doc)?
            };
            if let Some(dir) = out.parent().filter(|d| !d.as_os_str().is_empty()) {
                std::fs::create_dir_all(dir)
                    .with_context(|| format!("create {}", dir.display()))?;
            }
            std::fs::write(&out, bytes).with_context(|| format!("write {}", out.display()))?;
            summary(&doc, &out.display().to_string());
            Ok(())
        }
        Cmd::Build { input, out } => {
            let data = load_input(&input)?;
            let n = site::build(&out, &data)?;
            eprintln!("acu: wrote {n} files to {}", out.display());
            Ok(())
        }
        Cmd::Serve {
            input,
            addr,
            mcp,
            allow_remote_writes,
            mut allow_host,
        } => {
            let secret = secret::Secret::from_value(token).map_err(anyhow::Error::msg)?;
            if mcp.root.is_some() && input.data.is_none() {
                bail!(
                    "acu serve takes --root only with --data; pass -d atlas.json, or drop --root"
                );
            }
            if !allow_host.is_empty() && !addr.ip().is_loopback() {
                eprintln!("acu: {addr} answers any name, so --allow-host changes nothing; drop it, or listen on a loopback address");
            }
            allow_host.sort();
            allow_host.dedup();
            let why = serve_writes(mcp.read_only, addr, allow_remote_writes);
            if why == Some(mcp::atlas::REMOTE) && input.data.is_none() {
                eprintln!("acu: {addr} lets other computers reach the server, so the MCP write tools stay off; add --allow-remote-writes to turn them on");
            }
            let atlas = Arc::new(open_atlas(&input, &mcp, why)?);
            let live = Arc::new(mcp::Live::of(atlas));
            let studio = studio::Studio::new(live, studio::Mode::Serve, addr, None, None, secret)
                .with_allow_hosts(allow_host);
            tokio::runtime::Runtime::new()?.block_on(site::serve(Arc::new(studio)))
        }
        Cmd::Studio {
            project,
            addr,
            root,
            workspace,
        } => {
            let secret = secret::Secret::from_value(token).map_err(anyhow::Error::msg)?;
            if !addr.ip().is_loopback() {
                bail!("the studio listens on a loopback address only, such as 127.0.0.1:4321; use acu serve to share a map");
            }
            let root = match root.or_else(studio::setup::home) {
                Some(r) => r
                    .canonicalize()
                    .with_context(|| format!("find {}", r.display()))?,
                None => {
                    bail!("found no home folder; pass --root with the folder to pick projects from")
                }
            };
            let workspace = workspace
                .or_else(studio::setup::default_workspace)
                .context("found no cache folder; pass --workspace with a folder for clones")?;
            // An absolute workspace lets the picker match the folders of
            // clones; the first clone creates it.
            let workspace = std::path::absolute(&workspace)
                .with_context(|| format!("find {}", workspace.display()))?;
            let live = Arc::new(mcp::Live::empty());
            if let Some(p) = project {
                // Naming the project on the command line counts as trust;
                // a linked atlas.yaml stays refused, as in the picker.
                let file = if p.is_dir() { p.join("atlas.yaml") } else { p };
                if std::fs::symlink_metadata(&file).is_ok_and(|m| m.file_type().is_symlink()) {
                    bail!(
                        "{} is a symbolic link; replace it with a file, then start the studio again",
                        file.display()
                    );
                }
                let loaded = config::load(&file)?;
                let run = run_adapters(&loaded)?;
                live.set(Arc::new(mcp::Atlas::from_config(&file, run, None)?));
            }
            let studio = studio::Studio::new(
                live,
                studio::Mode::Studio,
                addr,
                Some(root),
                Some(workspace),
                secret,
            );
            tokio::runtime::Runtime::new()?.block_on(site::serve(Arc::new(studio)))
        }
        Cmd::Mcp { input, mcp, trust } => {
            let why = mcp.read_only.then_some(mcp::atlas::READ_ONLY);
            let live = if input.data.is_some() {
                Arc::new(mcp::Live::of(Arc::new(open_atlas(&input, &mcp, why)?)))
            } else {
                let (root, config) = match &input.config {
                    Some(c) => (
                        c.parent()
                            .filter(|p| !p.as_os_str().is_empty())
                            .unwrap_or(Path::new("."))
                            .to_path_buf(),
                        Some(c.clone()),
                    ),
                    None => {
                        let root = match &mcp.root {
                            Some(r) => r.clone(),
                            None => std::env::current_dir().context("find the current folder")?,
                        };
                        let file = root.join("atlas.yaml");
                        (root, file.is_file().then_some(file))
                    }
                };
                mcp::start::open(
                    &root,
                    config.as_deref(),
                    mcp::start::Options {
                        trust: trust || trusted_by_env(),
                        read_only: why,
                        cache: !mcp.no_cache,
                    },
                )?
            };
            tokio::runtime::Runtime::new()?.block_on(mcp::serve_stdio(live))
        }
        Cmd::Cache {
            action: CacheCmd::Clean { root },
        } => {
            let n = cache::clean(root.as_deref())?;
            eprintln!(
                "acu: deleted {n} cached file{} {}",
                if n == 1 { "" } else { "s" },
                match &root {
                    Some(r) => format!("of {}", r.display()),
                    None => "of every project".into(),
                }
            );
            Ok(())
        }
        Cmd::AgentSnippet { root } => {
            let root = match root {
                Some(r) => r,
                None => std::env::current_dir().context("find the current folder")?,
            };
            let root = root
                .canonicalize()
                .with_context(|| format!("find {}", root.display()))?;
            let exe = std::env::current_exe().context("find the acu program")?;
            print!("{}", snippet(&exe, &root));
            Ok(())
        }
        Cmd::Doctor { config } => doctor::run(config.as_deref()),
        Cmd::Check { input } => {
            let doc = match (&input.config, &input.data) {
                (_, Some(d)) => read_json(d)?,
                (c, None) => {
                    extract_unchecked(
                        c.as_deref().unwrap_or(Path::new("atlas.yaml")),
                        cache::Use::OFF,
                        &[],
                    )?
                    .0
                }
            };
            let rep = assemble::check(&doc);
            rep.print();
            if !rep.errors.is_empty() {
                bail!("{} problems found", rep.errors.len());
            }
            summary(&doc, "the check");
            eprintln!("acu: no problems found");
            Ok(())
        }
    }
}

/// Reports whether `ACU_TRUST` says to trust a folder without atlas.yaml:
/// `1`, `true` or `yes`.
fn trusted_by_env() -> bool {
    std::env::var("ACU_TRUST")
        .is_ok_and(|v| matches!(v.trim().to_ascii_lowercase().as_str(), "1" | "true" | "yes"))
}

/// Writes the text of `acu agent-snippet`: a paragraph for an agent's
/// instructions file, and the MCP client entry that starts acu in `root`.
fn snippet(exe: &Path, root: &Path) -> String {
    let entry = serde_json::json!({
        "mcpServers": {
            "atlas": {
                "command": exe.display().to_string(),
                "args": ["mcp", "--root", root.display().to_string()]
            }
        }
    });
    format!(
        "## For AGENTS.md or CLAUDE.md\n\n\
This repository has a code map server, `atlas` (Atlas Carries Us). Before you\n\
read files to find your way, call its `overview` tool: it describes the project,\n\
its folders and its most used units. Use `search` and `symbol` to find a function\n\
or type by name with its docs and tests, `neighbours` to see what uses it, and\n\
`read_source` to read only the lines you need.\n\n\
## For the MCP client's config\n\n\
{}\n\n\
Without atlas.yaml in the folder, acu detects the languages but runs no build\n\
tools until you add \"--trust\" to args, or set ACU_TRUST=1 in the entry's env.\n\
In Claude Code: claude mcp add atlas -- \"{}\" mcp --root \"{}\"\n",
        serde_json::to_string_pretty(&entry).unwrap_or_default(),
        exe.display(),
        root.display()
    )
}

/// Says why the MCP write tools of `serve` stay off, or `None` when they
/// work: `--read-only` turns them off, and so does an address that other
/// computers can reach, unless `--allow-remote-writes` lets them work there.
fn serve_writes(read_only: bool, addr: SocketAddr, allow_remote: bool) -> Option<&'static str> {
    if read_only {
        Some(mcp::atlas::READ_ONLY)
    } else if !addr.ip().is_loopback() && !allow_remote {
        Some(mcp::atlas::REMOTE)
    } else {
        None
    }
}

/// Reads a JSON file.
fn read_json(p: &Path) -> Result<Value> {
    let b = std::fs::read(p).with_context(|| format!("read {}", p.display()))?;
    serde_json::from_slice(&b)
        .with_context(|| format!("{} holds JSON that does not parse", p.display()))
}

/// Returns the data that `build` shows: a checked atlas.json, or the result
/// of `extract` on the config.
fn load_input(input: &Input) -> Result<Vec<u8>> {
    match (&input.config, &input.data) {
        (_, Some(d)) => {
            let doc = read_json(d)?;
            let rep = assemble::check(&doc);
            rep.print();
            if !rep.errors.is_empty() {
                bail!("{} does not pass the check", d.display());
            }
            Ok(serde_json::to_vec(&doc)?)
        }
        (c, None) => Ok(serde_json::to_vec(&extract(
            c.as_deref().unwrap_or(Path::new("atlas.yaml")),
            cache::Use::OFF,
            &[],
        )?)?),
    }
}

/// Opens the map that `serve` and `mcp` show: a finished atlas.json, read
/// again whenever the file changes, or the checked result of the adapters
/// and the config, which the MCP write tools can change.
fn open_atlas(
    input: &Input,
    opts: &McpArgs,
    read_only: Option<&'static str>,
) -> Result<mcp::Atlas> {
    if let Some(d) = &input.data {
        // Report problems but serve the file anyway, as `serve -d` always
        // has: a later `acu extract` may fix it, and the page reads it again.
        assemble::check(&read_json(d)?).print();
        return match &opts.root {
            Some(root) => mcp::Atlas::from_file(d, root, true),
            None => {
                let cwd = std::env::current_dir().context("find the current folder")?;
                mcp::Atlas::from_file(d, &cwd, false)
            }
        };
    }
    let path = input
        .config
        .clone()
        .unwrap_or_else(|| PathBuf::from("atlas.yaml"));
    let loaded = config::load(&path)?;
    let how = if opts.no_cache {
        cache::Use::OFF
    } else {
        cache::Use {
            lookup: cache::Lookup::Fresh,
            store: true,
        }
    };
    let run = run_adapters_using(&loaded, how, &[canonical(&path)])?;
    mcp::Atlas::from_config(&path, run, read_only)
}

/// Returns a path in canonical form when it exists, else as given, so the
/// cache can leave acu's own files out of a manifest.
fn canonical(p: &Path) -> PathBuf {
    p.canonicalize()
        .unwrap_or_else(|_| std::path::absolute(p).unwrap_or_else(|_| p.to_path_buf()))
}

/// What the adapters found: their merged document before acu applies the
/// config, the commit they read, and the repository roots that their paths
/// start from.
pub struct AdapterRun {
    /// The merged adapter documents.
    pub merged: Value,
    /// The commit that the first adapter read, when git knows it.
    pub commit: Option<String>,
    /// The repository root of each language, without repeats.
    pub repo_roots: Vec<PathBuf>,
    /// The files that changed since the adapters read them, when a part of
    /// the run came from a stale cache entry; empty otherwise.
    pub stale: Vec<String>,
}

/// Applies a config to a copy of the merged document and stamps the time.
pub fn apply_config(run: &AdapterRun, cfg: &config::Config) -> (Value, assemble::Report) {
    let mut doc = run.merged.clone();
    let ctx = assemble::Context {
        tool_version: env!("CARGO_PKG_VERSION").to_string(),
        generated: chrono::Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Secs, true),
        commit: run.commit.clone(),
    };
    let rep = assemble::apply(&mut doc, cfg, &ctx);
    (doc, rep)
}

/// Runs the adapters and applies the config, without the final check.
fn extract_unchecked(
    config_path: &Path,
    how: cache::Use,
    exclude: &[PathBuf],
) -> Result<(Value, assemble::Report)> {
    let loaded = config::load(config_path)?;
    let run = run_adapters_using(&loaded, how, exclude)?;
    Ok(apply_config(&run, &loaded.config))
}

/// Runs each language's adapter with its plugins and merges the documents.
pub fn run_adapters(loaded: &config::Loaded) -> Result<AdapterRun> {
    run_adapters_with(loaded, &|_| {})
}

/// Runs the adapters as [`run_adapters`] does, and hands each line of
/// progress to `progress`: acu's own lines and the adapters' messages.
pub fn run_adapters_with(
    loaded: &config::Loaded,
    progress: &(dyn Fn(&str) + Sync),
) -> Result<AdapterRun> {
    run_adapters_cached(loaded, cache::Use::OFF, &[], progress)?
        .context("acu ran no adapter; report this as a bug")
}

/// Takes each language's document from the cache, without running any
/// adapter. It returns `None` unless every language entry has a hit.
pub fn cached_run(
    loaded: &config::Loaded,
    lookup: cache::Lookup,
    exclude: &[PathBuf],
) -> Option<AdapterRun> {
    if lookup == cache::Lookup::Never {
        return None;
    }
    let how = cache::Use {
        lookup,
        store: false,
    };
    run_adapters_cached(loaded, how, exclude, &|_| {})
        .ok()
        .flatten()
}

/// Runs the adapters as [`run_adapters`] does, with the cache as `how`
/// says, for the commands that use it.
pub fn run_adapters_using(
    loaded: &config::Loaded,
    how: cache::Use,
    exclude: &[PathBuf],
) -> Result<AdapterRun> {
    run_adapters_cached(loaded, how, exclude, &|_| {})?
        .context("acu ran no adapter; report this as a bug")
}

/// Runs each language's adapter, or takes its document from the cache as
/// `how` allows, and merges the documents. `exclude` names files whose
/// changes do not count, such as atlas.yaml and the output. With
/// [`cache::Use`] `store` false and a lookup, a miss runs nothing and
/// returns `None`; that is how [`cached_run`] peeks.
fn run_adapters_cached(
    loaded: &config::Loaded,
    how: cache::Use,
    exclude: &[PathBuf],
    progress: &(dyn Fn(&str) + Sync),
) -> Result<Option<AdapterRun>> {
    let cfg = &loaded.config;
    for e in &cfg.entry_points {
        if e.adapter.is_none() && adapter::plugin_adapter(&e.plugin).is_none() {
            bail!(
                "entry-point plugin {}: acu does not know which adapter runs it; add `adapter:`",
                e.plugin
            );
        }
    }
    let peek = how.lookup != cache::Lookup::Never && !how.store;
    let store = if how == cache::Use::OFF {
        None
    } else {
        cache::Store::open(&loaded.dir)
    };
    let mut docs = Vec::new();
    let mut commit = None;
    let mut repo_roots: Vec<PathBuf> = Vec::new();
    let mut stale = Vec::new();
    for (index, lang) in cfg.languages.iter().enumerate() {
        let src = adapter::source(&loaded.dir, lang)?;
        if commit.is_none() {
            commit = src.commit.clone();
        }
        if !repo_roots.contains(&src.repo_root) {
            repo_roots.push(src.repo_root.clone());
        }
        let plugins: Vec<_> = cfg
            .entry_points
            .iter()
            .filter(|e| {
                e.adapter.as_deref().or(adapter::plugin_adapter(&e.plugin))
                    == Some(lang.adapter.as_str())
            })
            .collect();
        let keyed = match &store {
            Some(s) => match cache::fingerprint(lang, &plugins, &src.root) {
                Ok(fp) => Some((s, fp)),
                Err(e) => {
                    if peek {
                        return Ok(None);
                    }
                    eprintln!("acu: the cache skips the {} adapter: {e:#}", lang.adapter);
                    None
                }
            },
            None => None,
        };
        if let Some((s, fp)) = &keyed {
            let key = cache::Key { index, lang, fp };
            if let Some(hit) = s.lookup(&key, &src.root, exclude, how.lookup) {
                let line = format!(
                    "acu: took the {} adapter's output for {} from the cache{}",
                    lang.adapter,
                    src.root.display(),
                    if hit.changed.is_empty() {
                        String::new()
                    } else {
                        format!("; {}", cache::describe(&hit.changed))
                    }
                );
                eprintln!("{line}");
                progress(&line);
                // The map's paths start at the repository root; the
                // manifest's start at the language's root.
                let prefix = cache::prefix(&src.repo_root, &src.root);
                stale.extend(hit.changed.into_iter().map(|c| format!("{prefix}{c}")));
                docs.push(hit.doc);
                continue;
            }
        }
        if peek {
            return Ok(None);
        }
        let line = format!(
            "acu: running the {} adapter on {}",
            lang.adapter,
            src.root.display()
        );
        eprintln!("{line}");
        progress(&line);
        let before = keyed.as_ref().filter(|_| how.store).and_then(|_| {
            let skip = cache::Skip::new(&src.root, exclude, &lang.exclude);
            let m = cache::manifest(&src.root, None, &skip);
            if m.is_none() {
                eprintln!(
                    "acu: the cache skips the {} adapter: {} holds too many files to list; the next start runs it again",
                    lang.adapter,
                    src.root.display()
                );
            }
            m
        });
        let doc = adapter::run(lang, &src, &plugins, progress)?;
        if let (Some((s, fp)), Some(before)) = (&keyed, before) {
            s.store(
                &cache::Key { index, lang, fp },
                &src.root,
                exclude,
                before,
                &doc,
            );
        }
        docs.push(doc);
    }
    stale.sort();
    Ok(Some(AdapterRun {
        merged: assemble::merge(docs)?,
        commit,
        repo_roots,
        stale,
    }))
}

/// Runs the adapters, applies the config and checks the result; any error
/// stops it.
fn extract(config_path: &Path, how: cache::Use, exclude: &[PathBuf]) -> Result<Value> {
    let (doc, mut rep) = extract_unchecked(config_path, how, exclude)?;
    let check = assemble::check(&doc);
    rep.errors.extend(check.errors);
    rep.warnings.extend(check.warnings);
    rep.print();
    if !rep.errors.is_empty() {
        bail!(
            "{} problems found; fix them and run again",
            rep.errors.len()
        );
    }
    Ok(doc)
}

/// Writes one line that counts what a document holds.
fn summary(doc: &Value, target: &str) {
    let n = |k: &str| doc.get(k).and_then(Value::as_array).map_or(0, Vec::len);
    eprintln!(
        "acu: {target}: {} containers, {} symbols, {} edges, {} entry points, {} regions, {} tour steps",
        n("containers"),
        n("symbols"),
        n("edges"),
        n("entryPoints"),
        n("regions"),
        n("tour")
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn writes_stay_off_on_a_reachable_address_unless_allowed() {
        let local: SocketAddr = "127.0.0.1:4321".parse().unwrap();
        let open: SocketAddr = "0.0.0.0:4321".parse().unwrap();
        assert_eq!(serve_writes(false, local, false), None);
        assert_eq!(
            serve_writes(true, local, false),
            Some(mcp::atlas::READ_ONLY)
        );
        assert_eq!(serve_writes(false, open, false), Some(mcp::atlas::REMOTE));
        assert_eq!(serve_writes(false, open, true), None);
        assert_eq!(serve_writes(true, open, true), Some(mcp::atlas::READ_ONLY));
    }

    #[test]
    fn root_goes_with_data_or_a_folder_without_config() {
        // acu mcp takes --root alone: the folder to map without atlas.yaml.
        assert!(Cli::try_parse_from(["acu", "mcp", "--root", "x"]).is_ok());
        assert!(Cli::try_parse_from(["acu", "mcp", "--root", "x", "--trust"]).is_ok());
        assert!(Cli::try_parse_from(["acu", "mcp", "-c", "a.yaml", "--root", "x"]).is_err());
        assert!(Cli::try_parse_from(["acu", "mcp", "-d", "a.json", "--root", "x"]).is_ok());
        assert!(Cli::try_parse_from(["acu", "agent-snippet", "--root", "x"]).is_ok());
        assert!(Cli::try_parse_from(["acu", "serve", "--allow-remote-writes"]).is_ok());
        assert!(Cli::try_parse_from(["acu", "studio", "some/folder", "--root", "/"]).is_ok());
        let Ok(Cli {
            cmd: Cmd::Serve { allow_host, .. },
        }) = Cli::try_parse_from([
            "acu",
            "serve",
            "--allow-host",
            "A.example:80",
            "--allow-host",
            "b.example:81",
        ])
        else {
            panic!("serve with --allow-host parses");
        };
        assert_eq!(allow_host, ["a.example:80", "b.example:81"]);
        assert!(Cli::try_parse_from(["acu", "serve", "--allow-host", "no pe:80"]).is_err());
        assert!(Cli::try_parse_from(["acu", "studio", "--allow-host", "a.example:80"]).is_err());
    }

    #[test]
    fn the_studio_takes_a_free_port_and_acu_serve_keeps_4321() {
        let Ok(Cli {
            cmd: Cmd::Studio { addr, .. },
        }) = Cli::try_parse_from(["acu", "studio"])
        else {
            panic!("acu studio parses");
        };
        assert_eq!(addr, "127.0.0.1:0".parse::<SocketAddr>().unwrap());
        let Ok(Cli {
            cmd: Cmd::Serve { addr, .. },
        }) = Cli::try_parse_from(["acu", "serve"])
        else {
            panic!("acu serve parses");
        };
        assert_eq!(addr, "127.0.0.1:4321".parse::<SocketAddr>().unwrap());
    }
}
