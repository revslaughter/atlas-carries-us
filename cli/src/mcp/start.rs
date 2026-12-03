//! How `acu mcp` starts in a folder without atlas.yaml. It finds the
//! languages as the studio does, keeps the config it would propose in
//! memory, and writes nothing to the folder. With or without a config, the
//! server answers at once: from a cache entry, or in text mode, where
//! `overview` and `read_source` work from the files. The adapters run in a
//! background thread, for a detected config only with trust, and their map
//! replaces text mode or a stale entry when they finish.

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Instant;

use anyhow::{Context, Result};

use super::atlas::{Atlas, Live};
use super::read::Sources;
use crate::cache;
use crate::config;
use crate::studio::folder::Folder;
use crate::studio::setup;

/// Why text mode shows no map.
#[derive(Debug, Clone, PartialEq)]
pub enum Waiting {
    /// The adapters run now.
    Building,
    /// acu found no language that one of its adapters reads.
    NoLanguage,
    /// The adapters would run the project's build tools, and nobody said
    /// to trust the folder.
    NeedsTrust,
    /// The adapters failed; the text says how.
    Failed(String),
}

/// The state of text mode: why no map shows, and since when.
pub struct Pending {
    /// When acu started to wait.
    started: Instant,
    /// Why no map shows now.
    state: Mutex<Waiting>,
}

impl Pending {
    /// Starts to wait for the given reason.
    pub fn new(state: Waiting) -> Pending {
        Pending {
            started: Instant::now(),
            state: Mutex::new(state),
        }
    }

    /// Changes the reason.
    pub fn set(&self, state: Waiting) {
        match self.state.lock() {
            Ok(mut g) => *g = state,
            Err(p) => *p.into_inner() = state,
        }
    }

    /// Returns the reason.
    pub fn state(&self) -> Waiting {
        match self.state.lock() {
            Ok(g) => g.clone(),
            Err(p) => p.into_inner().clone(),
        }
    }

    /// Says why the map tools cannot answer, and what works meanwhile.
    pub fn message(&self) -> String {
        match self.state() {
            Waiting::Building => format!(
                "acu: the map is still building ({} s so far); overview and read_source work now, so call again later for this tool",
                self.started.elapsed().as_secs()
            ),
            Waiting::NoLanguage => "acu: acu found no language here that its adapters read (Go, TypeScript, JavaScript, Rust or Python), so no map exists; overview and read_source still work".into(),
            Waiting::NeedsTrust => format!(
                "acu: no map exists yet, because building one runs this folder's own build tools; {TRUST_HINT}; overview and read_source work now"
            ),
            Waiting::Failed(e) => format!(
                "acu: the adapters failed, so no map exists: {e}; overview and read_source still work"
            ),
        }
    }
}

/// How a person lets acu run a folder's build tools.
pub const TRUST_HINT: &str =
    "if you trust this code, start acu mcp with --trust, or set ACU_TRUST=1 in the client's config";

/// A config that acu found for a folder, with a line that describes it.
pub struct Detection {
    /// The config, as the studio would propose it.
    pub config: config::Config,
    /// The languages and their folders, such as "go in the top folder,
    /// typescript in web/".
    pub summary: String,
}

/// Finds the languages in `root` and builds the config that the studio
/// would propose; `None` when acu finds no language.
pub fn detect(root: &Path) -> Result<Option<Detection>> {
    let dir = Folder::open(root, root).with_context(|| format!("open {}", root.display()))?;
    let found = setup::detect(&dir);
    if found.languages.is_empty() {
        return Ok(None);
    }
    let text = setup::proposal(&dir, &found);
    let value = config::parse_yaml(&text).map_err(anyhow::Error::msg)?;
    let problems = config::validate(&value, config::CONFIG_SCHEMA)?;
    if !problems.is_empty() {
        anyhow::bail!(
            "the config that acu detected breaks the schema: {}",
            problems.join("; ")
        );
    }
    let config: config::Config = serde_json::from_value(value)?;
    let summary = found
        .languages
        .iter()
        .map(|l| {
            if l.root == "." {
                format!("{} in the top folder", l.adapter)
            } else {
                format!("{} in {}/", l.adapter, l.root)
            }
        })
        .collect::<Vec<_>>()
        .join(", ");
    Ok(Some(Detection { config, summary }))
}

/// How `acu mcp` opens its map.
#[derive(Debug, Clone, Copy)]
pub struct Options {
    /// Run the adapters on a config that acu detected; a config that a
    /// person wrote counts as trusted anyway.
    pub trust: bool,
    /// Why the write tools stay off, or `None` when they may work.
    pub read_only: Option<&'static str>,
    /// Read and write the cache of adapter output.
    pub cache: bool,
}

/// The config behind a map: a file that a person wrote, or a detection.
enum Source {
    /// atlas.yaml at this path.
    File(PathBuf),
    /// A config that acu detected, with its note for `overview`.
    Detected(String),
}

/// Opens the map that `acu mcp` serves from a folder: `config` when given,
/// else a config that acu detects. A fresh or stale cache entry goes on
/// show at once. Otherwise text mode shows until the adapters finish in a
/// background thread. They run only for a config that a person wrote, or
/// with `trust`; a stale entry gets replaced the same way.
pub fn open(root: &Path, config: Option<&Path>, o: Options) -> Result<Arc<Live>> {
    let root: PathBuf = root
        .canonicalize()
        .with_context(|| format!("find {}", root.display()))?;
    let (loaded, source, trusted) = match config {
        Some(path) => {
            let loaded = config::load(path)?;
            let path = path
                .canonicalize()
                .with_context(|| format!("find {}", path.display()))?;
            (Some(loaded), Source::File(path), true)
        }
        None => match detect(&root)? {
            Some(d) => {
                let note = format!(
                    "acu found no atlas.yaml, so it detected the languages: {}. The map rests on that guess; acu studio writes a config to keep",
                    d.summary
                );
                eprintln!(
                    "acu: no atlas.yaml in {}; found {}",
                    root.display(),
                    d.summary
                );
                let loaded = config::Loaded {
                    config: d.config,
                    dir: root.clone(),
                };
                (Some(loaded), Source::Detected(note), o.trust)
            }
            None => {
                eprintln!(
                    "acu: no atlas.yaml and no known language in {}; serving its files only",
                    root.display()
                );
                (
                    None,
                    Source::Detected(
                        "acu found no atlas.yaml and no language that its adapters read; only the files show".into(),
                    ),
                    false,
                )
            }
        },
    };
    let exclude: Vec<PathBuf> = match &source {
        Source::File(p) => vec![p.clone()],
        Source::Detected(_) => Vec::new(),
    };
    let Some(loaded) = loaded else {
        let pending = Arc::new(Pending::new(Waiting::NoLanguage));
        let note = match source {
            Source::Detected(n) => n,
            Source::File(_) => String::new(),
        };
        return Ok(Arc::new(Live::of(Arc::new(Atlas::text(
            &root,
            Sources::new(vec![root.clone()], None, true),
            pending,
            note,
            Some(super::atlas::NO_CONFIG),
        )?))));
    };
    let ctx = Arc::new(Build {
        root: root.clone(),
        loaded,
        source,
        exclude,
        o,
    });
    if o.cache {
        if let Some(run) = crate::cached_run(&ctx.loaded, cache::Lookup::Stale, &ctx.exclude) {
            let stale = run.stale.clone();
            match ctx.atlas(run) {
                Ok(atlas) => return Ok(stale_or_fresh(ctx, atlas, stale, trusted)),
                // The cached output may not fit the config as it stands now,
                // such as a region that names a new package. A new run may.
                Err(e) => eprintln!(
                    "acu: the cached map does not fit the config now ({e:#}); acu shows the files until a new map exists"
                ),
            }
        }
    }
    let state = if trusted {
        Waiting::Building
    } else {
        Waiting::NeedsTrust
    };
    let pending = Arc::new(Pending::new(state));
    let (note, read_only) = match &ctx.source {
        Source::File(_) => (String::new(), o.read_only),
        Source::Detected(n) => (n.clone(), Some(super::atlas::NO_CONFIG)),
    };
    let sources = match &ctx.source {
        // The map to come reads the languages' repository roots and walks
        // none of them; show the same files meanwhile.
        Source::File(_) => {
            let mut roots: Vec<PathBuf> = ctx
                .loaded
                .config
                .languages
                .iter()
                .filter_map(|l| crate::adapter::source(&ctx.loaded.dir, l).ok())
                .filter_map(|s| s.repo_root.canonicalize().ok())
                .collect();
            roots.sort();
            roots.dedup();
            Sources::new(roots, None, false)
        }
        Source::Detected(_) => Sources::new(vec![root.clone()], None, true),
    };
    let text = Atlas::text(&root, sources, pending.clone(), note, read_only)?;
    let live = Arc::new(Live::of(Arc::new(text)));
    if trusted {
        background(ctx, live.clone(), Report::Pending(pending));
    } else {
        eprintln!("acu: runs no build tools without trust; {TRUST_HINT}");
    }
    Ok(live)
}

/// Puts a map from the cache on show. A stale one carries a note, and, with
/// trust, a new map builds in the background to replace it.
fn stale_or_fresh(ctx: Arc<Build>, atlas: Atlas, stale: Vec<String>, trusted: bool) -> Arc<Live> {
    if stale.is_empty() {
        return Arc::new(Live::of(Arc::new(atlas)));
    }
    let hint = Arc::new(Mutex::new(
        if trusted {
            "acu builds a new map now; call again soon for exact answers"
        } else {
            TRUST_HINT
        }
        .to_string(),
    ));
    let atlas = atlas.with_stale(stale, hint.clone());
    let live = Arc::new(Live::of(Arc::new(atlas)));
    if trusted {
        background(ctx, live.clone(), Report::Hint(hint));
    }
    live
}

/// What a background run needs: the folder, its config and the options.
struct Build {
    /// The canonical project folder.
    root: PathBuf,
    /// The config, from a file or detected.
    loaded: config::Loaded,
    /// Where the config came from.
    source: Source,
    /// Files whose changes the cache ignores: atlas.yaml.
    exclude: Vec<PathBuf>,
    /// The options of `acu mcp`.
    o: Options,
}

impl Build {
    /// Opens the map from an adapter run.
    fn atlas(&self, run: crate::AdapterRun) -> Result<Atlas> {
        match &self.source {
            Source::File(path) => Atlas::from_config(path, run, self.o.read_only),
            Source::Detected(note) => {
                Atlas::from_detected(&self.root, run, &self.loaded.config, note.clone())
            }
        }
    }

    /// The revision of atlas.yaml on disk now, for a config from a file;
    /// `None` for a detected config, which takes no drafts.
    fn revision(&self) -> Option<String> {
        match &self.source {
            Source::File(path) => Some(
                std::fs::read_to_string(path)
                    .map(|t| super::atlas::revision(&t))
                    .unwrap_or_default(),
            ),
            Source::Detected(_) => None,
        }
    }

    /// Runs the adapters, storing their output when the cache is on.
    fn run(&self) -> Result<Atlas> {
        let how = if self.o.cache {
            cache::Use {
                lookup: cache::Lookup::Never,
                store: true,
            }
        } else {
            cache::Use::OFF
        };
        let run = crate::run_adapters_using(&self.loaded, how, &self.exclude)?;
        self.atlas(run)
    }
}

/// Where a background run reports a failure, so that the agent sees it in
/// its answers and not only on standard error.
enum Report {
    /// Text mode: the map tools answer with the reason.
    Pending(Arc<Pending>),
    /// A stale map on show: its note says the rebuild failed.
    Hint(Arc<Mutex<String>>),
}

/// Runs the adapters in a background thread and puts the map on show. On a
/// failure, `report` records the reason; a stale map stays on show with its
/// note. When atlas.yaml changes during the run, as a draft does, the new
/// map applies it again before it goes on show, so the draft stays.
fn background(ctx: Arc<Build>, live: Arc<Live>, report: Report) {
    eprintln!("acu: building the map in the background");
    std::thread::spawn(move || {
        let before = ctx.revision();
        let built = ctx.run().and_then(|a| {
            let a = Arc::new(a.sharing(live.write_lock()));
            let changed = || match &before {
                Some(b) => a.config_text().map(|(_, rev)| rev != *b).unwrap_or(true),
                None => false,
            };
            live.install(a.clone(), changed).map_err(anyhow::Error::msg)
        });
        match built {
            Ok(()) => eprintln!("acu: the map is ready"),
            Err(e) => {
                let msg = format!("{e:#}");
                eprintln!("acu: the adapters failed: {msg}");
                match report {
                    Report::Pending(p) => p.set(Waiting::Failed(msg)),
                    Report::Hint(h) => {
                        if let Ok(mut h) = h.lock() {
                            *h = format!(
                                "acu could not build a new map ({msg}); answers come from the old map until the cause is fixed and acu starts again"
                            );
                        }
                    }
                }
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Trust on, cache off, writes allowed.
    const OPTS: Options = Options {
        trust: true,
        read_only: None,
        cache: false,
    };

    #[test]
    fn detect_finds_a_language_and_writes_nothing() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(
            dir.path().join("go.mod"),
            "module example.com/x\n\ngo 1.22\n",
        )
        .unwrap();
        std::fs::write(dir.path().join("x.go"), "package x\n").unwrap();
        let root = dir.path().canonicalize().unwrap();
        let d = detect(&root).unwrap().expect("a language");
        assert_eq!(d.config.languages[0].adapter, "go");
        assert_eq!(d.summary, "go in the top folder");
        assert!(!root.join("atlas.yaml").exists());
    }

    #[test]
    fn a_folder_without_a_language_stays_in_text_mode() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("README.md"), "# Notes\n\nPlain notes.\n").unwrap();
        std::fs::write(dir.path().join("main.c"), "int main(void) { return 0; }\n").unwrap();
        assert!(detect(dir.path()).unwrap().is_none());
        let live = open(dir.path(), None, OPTS).unwrap();
        let atlas = live.get().unwrap();
        let why = atlas.waiting().expect("text mode");
        assert!(why.contains("found no language"), "{why}");
        // Outside git, the read tools still see the files.
        assert_eq!(atlas.sources().files(), vec!["README.md", "main.c"]);
    }

    #[test]
    fn without_trust_no_adapter_runs() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(
            dir.path().join("go.mod"),
            "module example.com/x\n\ngo 1.22\n",
        )
        .unwrap();
        let o = Options {
            trust: false,
            ..OPTS
        };
        let live = open(dir.path(), None, o).unwrap();
        let why = live.get().unwrap().waiting().unwrap();
        assert!(why.contains("--trust"), "{why}");
    }

    /// Writes an atlas.yaml whose one language runs `command`, and loads
    /// it into a background run.
    fn build_with(dir: &Path, command: &str) -> Arc<Build> {
        let path = dir.join("atlas.yaml");
        std::fs::write(
            &path,
            format!("version: 1\nproject:\n  name: x\nlanguages:\n  - adapter: go\n    command: [{command}]\n"),
        )
        .unwrap();
        let path = path.canonicalize().unwrap();
        Arc::new(Build {
            root: dir.canonicalize().unwrap(),
            loaded: config::load(&path).unwrap(),
            source: Source::File(path.clone()),
            exclude: vec![path],
            o: OPTS,
        })
    }

    #[test]
    fn a_failed_rebuild_replaces_the_stale_hint() {
        let dir = tempfile::tempdir().unwrap();
        let ctx = build_with(dir.path(), "\"false\"");
        let pending = Arc::new(Pending::new(Waiting::Building));
        let sources = Sources::new(vec![dir.path().to_path_buf()], None, true);
        let text = Atlas::text(dir.path(), sources, pending, String::new(), None).unwrap();
        let hint = Arc::new(Mutex::new("acu builds a new map now".to_string()));
        let atlas = text.with_stale(vec!["a.go".into()], hint.clone());
        let live = Arc::new(Live::of(Arc::new(atlas)));
        background(ctx, live.clone(), Report::Hint(hint.clone()));
        let start = Instant::now();
        while hint.lock().unwrap().starts_with("acu builds") {
            assert!(start.elapsed().as_secs() < 30, "the rebuild never ended");
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        let note = live.get().unwrap().stale_note().unwrap();
        assert!(
            note.contains("could not build a new map") && note.contains("adapter failed"),
            "{note}"
        );
    }

    #[test]
    fn a_draft_changes_the_revision_that_the_rebuild_compares() {
        let dir = tempfile::tempdir().unwrap();
        let ctx = build_with(dir.path(), "\"false\"");
        let before = ctx.revision().expect("a config file has a revision");
        let path = dir.path().join("atlas.yaml");
        let mut text = std::fs::read_to_string(&path).unwrap();
        text.push_str("regions:\n  - id: core\n    name: Core\n");
        std::fs::write(&path, text).unwrap();
        assert_ne!(ctx.revision().unwrap(), before);
    }

    #[test]
    fn text_mode_for_a_config_walks_no_folder() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("notes.txt"), "private\n").unwrap();
        let ctx = build_with(dir.path(), "\"false\"");
        let path = match &ctx.source {
            Source::File(p) => p.clone(),
            Source::Detected(_) => unreachable!(),
        };
        let o = Options {
            cache: false,
            ..OPTS
        };
        let live = open(dir.path(), Some(&path), o).unwrap();
        // The map to come lists no files outside git, so text mode lists
        // none either; the folder holds no repository.
        assert!(live.get().unwrap().sources().files().is_empty());
    }

    #[test]
    fn messages_name_what_works_meanwhile() {
        let p = Pending::new(Waiting::Building);
        assert!(p.message().contains("still building"));
        p.set(Waiting::Failed("go: not found".into()));
        assert!(p.message().contains("go: not found"));
        assert!(p.message().starts_with("acu: "));
    }
}
