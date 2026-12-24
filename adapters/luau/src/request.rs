//! The request that acu sends on standard input (protocol 1, see
//! `docs/adapters.md`), and the options that only the Luau adapter reads.

use serde::Deserialize;

/// What the acu command asks the adapter to read.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Request {
    /// The protocol version; this adapter speaks 1.
    pub protocol: u32,
    /// The repository root; every path in the output starts there.
    pub repo_root: String,
    /// The folder to read: usually the one that holds the Rojo project file.
    pub root: String,
    /// Globs of files to keep; an empty list keeps all.
    pub include: Vec<String>,
    /// Globs of files to leave out.
    pub exclude: Vec<String>,
    /// Globs of test files; an empty list takes the adapter's defaults.
    pub tests: Vec<String>,
    /// The settings that only this adapter reads.
    pub options: Options,
    /// The entry-point plugins to switch on.
    pub entry_points: Vec<PluginConfig>,
}

/// The settings that only the Luau adapter reads.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Options {
    /// The Rojo project file, relative to the root. The default is
    /// `default.project.json`, when it exists.
    pub project: Option<String>,
}

/// Switches on one entry-point plugin.
#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct PluginConfig {
    /// The plugin's name: "roblox-loop", "roblox-remote" or "roblox-script".
    pub plugin: String,
    /// The plugin's options, as atlas.yaml writes them.
    pub options: serde_json::Value,
}
