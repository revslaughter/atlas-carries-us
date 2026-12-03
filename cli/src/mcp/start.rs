//! How `acu mcp` starts in a folder without atlas.yaml. It finds the
//! languages as the studio does, keeps the config it would propose in
//! memory, and writes nothing to the folder. The server answers at once in
//! text mode: `overview` and `read_source` work from the files. With trust,
//! the adapters run in a background thread, and the map replaces text mode
//! when they finish.

use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::Instant;

use anyhow::{Context, Result};

use super::atlas::{Atlas, Live};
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

/// Opens a folder without atlas.yaml: text mode at once, and, with `trust`,
/// the adapters in a background thread whose map then goes on show.
pub fn open(root: &Path, trust: bool) -> Result<Arc<Live>> {
    let root: PathBuf = root
        .canonicalize()
        .with_context(|| format!("find {}", root.display()))?;
    let found = detect(&root)?;
    let state = match (&found, trust) {
        (None, _) => Waiting::NoLanguage,
        (Some(_), false) => Waiting::NeedsTrust,
        (Some(_), true) => Waiting::Building,
    };
    let note = match &found {
        Some(d) => format!(
            "acu found no atlas.yaml, so it detected the languages: {}. The map rests on that guess; acu studio writes a config to keep",
            d.summary
        ),
        None => "acu found no atlas.yaml and no language that its adapters read; only the files show".into(),
    };
    let pending = Arc::new(Pending::new(state.clone()));
    let live = Arc::new(Live::of(Arc::new(Atlas::text(
        &root,
        pending.clone(),
        note.clone(),
    )?)));
    match (found, state) {
        (Some(d), Waiting::Building) => {
            eprintln!(
                "acu: no atlas.yaml in {}; mapping {} in the background",
                root.display(),
                d.summary
            );
            let live = live.clone();
            std::thread::spawn(move || {
                let built = build(&root, d, note).and_then(|a| {
                    let a = a.sharing(live.write_lock());
                    live.install(Arc::new(a), || false)
                        .map_err(anyhow::Error::msg)
                });
                match built {
                    Ok(()) => eprintln!("acu: the map is ready"),
                    Err(e) => {
                        let msg = format!("{e:#}");
                        eprintln!("acu: the adapters failed: {msg}; text mode stays on");
                        pending.set(Waiting::Failed(msg));
                    }
                }
            });
        }
        (Some(d), _) => eprintln!(
            "acu: no atlas.yaml in {}; found {}, but runs no build tools without trust; {TRUST_HINT}",
            root.display(),
            d.summary
        ),
        (None, _) => eprintln!(
            "acu: no atlas.yaml and no known language in {}; serving its files only",
            root.display()
        ),
    }
    Ok(live)
}

/// Runs the adapters on a detected config and opens the map.
fn build(root: &Path, d: Detection, note: String) -> Result<Atlas> {
    let loaded = config::Loaded {
        config: d.config,
        dir: root.to_path_buf(),
    };
    let run = crate::run_adapters(&loaded)?;
    Atlas::from_detected(root, run, &loaded.config, note)
}

#[cfg(test)]
mod tests {
    use super::*;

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
        let live = open(dir.path(), true).unwrap();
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
        let live = open(dir.path(), false).unwrap();
        let why = live.get().unwrap().waiting().unwrap();
        assert!(why.contains("--trust"), "{why}");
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
