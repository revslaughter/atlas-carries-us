//! The brief that `overview` gives about a project before any person writes
//! text for it: the README's title and first paragraph, the top folders and
//! their files, where the tests sit, and, once a map exists, the entry
//! points and the units that other units use most. It needs no regions and
//! no tour, so it works in a folder that nobody configured.

use std::collections::{BTreeMap, HashMap};

use serde_json::Value;

use super::atlas::Snapshot;
use super::read::{cut, Sources};

/// How many folders and units the brief lists at most.
const TOP: usize = 10;

/// Writes the brief from the files that the read tools see and, when given,
/// the map.
pub fn brief(src: &Sources, snap: Option<&Snapshot>) -> String {
    let files = src.files();
    let mut out = String::new();
    out.push_str(&format!(
        "Files: {} that the read tools can open{}.\n",
        files.len(),
        if src.walked() {
            " (no git here, so acu walked the folder)"
        } else {
            ""
        }
    ));
    if let Some((path, title, para)) = readme(src, &files) {
        out.push_str(&format!("Readme ({path}): {title}\n"));
        if !para.is_empty() {
            out.push_str(&format!("  {}\n", cut(&para, 400)));
        }
    }
    let folders = folders(&files);
    if !folders.is_empty() {
        out.push_str("Top folders (files; most common extensions):\n");
        for (f, n, ext) in folders.iter().take(TOP) {
            out.push_str(&format!("  {f} ({n}; {ext})\n"));
        }
        if folders.len() > TOP {
            out.push_str(&format!("  … and {} more folders.\n", folders.len() - TOP));
        }
    }
    let tests = test_folders(&files);
    if !tests.is_empty() {
        let shown: Vec<String> = tests
            .iter()
            .take(TOP)
            .map(|(f, n)| format!("{f} ({n})"))
            .collect();
        out.push_str(&format!(
            "Test files sit in: {}{}\n",
            shown.join(", "),
            if tests.len() > TOP { ", …" } else { "" }
        ));
    }
    if let Some(snap) = snap {
        out.push_str(&map_part(snap));
    }
    out
}

/// Finds the README nearest the top, and returns its path, its title and
/// its first paragraph.
fn readme(src: &Sources, files: &[String]) -> Option<(String, String, String)> {
    let path = files
        .iter()
        .filter(|f| {
            let name = f.rsplit('/').next().unwrap_or(f).to_ascii_lowercase();
            name.starts_with("readme")
        })
        .min_by_key(|f| (f.matches('/').count(), f.len()))?
        .clone();
    let text = src.read_text(&path)?;
    let (title, para) = title_and_paragraph(&text);
    Some((path, title, para))
}

/// Returns a document's first heading, or its first line, and the first
/// paragraph of plain text after it. Lines of markup, such as badges,
/// pictures and HTML tags, do not count as text.
pub fn title_and_paragraph(text: &str) -> (String, String) {
    let mut title = String::new();
    let mut para: Vec<&str> = Vec::new();
    let lines: Vec<&str> = text.lines().collect();
    for (i, raw) in lines.iter().enumerate() {
        let t = raw.trim();
        let underline = lines
            .get(i + 1)
            .is_some_and(|n| n.trim().len() >= 3 && n.trim().chars().all(|c| "=-~^*".contains(c)));
        if title.is_empty() {
            if let Some(h) = t.strip_prefix('#') {
                title = h.trim_start_matches('#').trim().to_string();
            } else if underline && !t.is_empty() {
                title = t.to_string();
            }
            continue;
        }
        let markup = t.starts_with(['<', '[', '!', '|', '#', '='])
            || t.starts_with("```")
            || t.starts_with("..")
            || t.chars().all(|c| "=-~^*".contains(c));
        if t.is_empty() || markup {
            if !para.is_empty() {
                break;
            }
            continue;
        }
        para.push(t);
    }
    if title.is_empty() {
        title = lines
            .iter()
            .map(|l| l.trim())
            .find(|l| !l.is_empty())
            .unwrap_or("")
            .to_string();
    }
    (cut(&untag(&title), 120), para.join(" "))
}

/// Drops HTML tags from a line. When nothing else remains, it keeps the
/// first `alt` text, as a README that shows its title as a picture has.
fn untag(line: &str) -> String {
    let mut out = String::new();
    let mut alt = String::new();
    let mut rest = line;
    while let Some(open) = rest.find('<') {
        out.push_str(&rest[..open]);
        let Some(close) = rest[open..].find('>') else {
            rest = &rest[open..];
            break;
        };
        let tag = &rest[open..open + close];
        if alt.is_empty() {
            if let Some(a) = tag.split("alt=\"").nth(1) {
                alt = a.split('"').next().unwrap_or("").to_string();
            }
        }
        rest = &rest[open + close + 1..];
    }
    out.push_str(rest);
    let out = out.trim().to_string();
    if out.is_empty() {
        alt
    } else {
        out
    }
}

/// Counts files per top folder, with the three most common extensions of
/// each, most files first. Files at the top count under `./`.
pub fn folders(files: &[String]) -> Vec<(String, usize, String)> {
    let mut by: BTreeMap<String, (usize, HashMap<String, usize>)> = BTreeMap::new();
    for f in files {
        let top = match f.split_once('/') {
            Some((d, _)) => format!("{d}/"),
            None => "./".to_string(),
        };
        let name = f.rsplit('/').next().unwrap_or(f);
        let ext = match name.rsplit_once('.') {
            Some((stem, e)) if !stem.is_empty() => format!(".{e}"),
            _ => "(none)".to_string(),
        };
        let e = by.entry(top).or_default();
        e.0 += 1;
        *e.1.entry(ext).or_default() += 1;
    }
    let mut out: Vec<(String, usize, String)> = by
        .into_iter()
        .map(|(f, (n, exts))| {
            let mut exts: Vec<(String, usize)> = exts.into_iter().collect();
            exts.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
            let shown: Vec<String> = exts
                .iter()
                .take(3)
                .map(|(e, n)| format!("{e} {n}"))
                .collect();
            (f, n, shown.join(", "))
        })
        .collect();
    out.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    out
}

/// Reports whether a path looks like a test file or sits in a test folder,
/// by the naming habits that most projects share.
pub fn is_test(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    let mut parts = lower.split('/').collect::<Vec<_>>();
    let name = parts.pop().unwrap_or("");
    let folder = parts.iter().any(|p| {
        matches!(
            *p,
            "test" | "tests" | "__tests__" | "spec" | "specs" | "testdata" | "testing"
        )
    });
    let stem = name.split('.').next().unwrap_or(name);
    folder
        || stem.ends_with("_test")
        || stem.ends_with("_spec")
        || stem.starts_with("test_")
        || name.contains(".test.")
        || name.contains(".spec.")
}

/// Counts test files per folder, most first.
pub fn test_folders(files: &[String]) -> Vec<(String, usize)> {
    let mut by: BTreeMap<String, usize> = BTreeMap::new();
    for f in files.iter().filter(|f| is_test(f)) {
        let dir = match f.rsplit_once('/') {
            Some((d, _)) => format!("{d}/"),
            None => "./".to_string(),
        };
        *by.entry(dir).or_default() += 1;
    }
    let mut out: Vec<(String, usize)> = by.into_iter().collect();
    out.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    out
}

/// Lists the entry points and the units with the most uses from other
/// units.
fn map_part(snap: &Snapshot) -> String {
    let mut out = String::new();
    let entries: Vec<&str> = snap.doc["entryPoints"]
        .as_array()
        .map(|a| a.iter().filter_map(|e| e["name"].as_str()).collect())
        .unwrap_or_default();
    if !entries.is_empty() {
        let shown: Vec<&str> = entries.iter().take(TOP).copied().collect();
        out.push_str(&format!(
            "Entry points ({}): {}{}\n",
            entries.len(),
            shown.join(", "),
            if entries.len() > TOP { ", …" } else { "" }
        ));
    }
    let mut fan_in: HashMap<&str, usize> = HashMap::new();
    for e in snap.doc["edges"]
        .as_array()
        .map(Vec::as_slice)
        .unwrap_or(&[])
    {
        let unit = |k: &str| {
            e.get(k)
                .and_then(Value::as_str)
                .and_then(|id| snap.index.unit_of.get(id))
        };
        if let (Some(from), Some(to)) = (unit("from"), unit("to")) {
            if from != to {
                *fan_in.entry(to.as_str()).or_default() += 1;
            }
        }
    }
    let mut top: Vec<(&str, usize)> = fan_in.into_iter().collect();
    top.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(b.0)));
    if !top.is_empty() {
        let path_of: HashMap<&str, &str> = snap
            .index
            .units
            .iter()
            .map(|(id, path, _, _)| (id.as_str(), path.as_str()))
            .collect();
        out.push_str("Units that other units use most (uses from other units):\n");
        for (id, n) in top.iter().take(TOP) {
            out.push_str(&format!(
                "  {} ({n}) — {id}\n",
                path_of.get(id).copied().unwrap_or("")
            ));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn readme_title_skips_badges_and_takes_the_first_paragraph() {
        let text = "# chi\n\n[![Go](badge.svg)](x)\n\n`chi` is a lightweight router\nfor Go.\n\nMore text.\n";
        let (t, p) = title_and_paragraph(text);
        assert_eq!(t, "chi");
        assert_eq!(p, "`chi` is a lightweight router for Go.");
        let pic = "# <img alt=\"chi\" src=\"chi.svg\" width=\"220\" />\n\nA router.\n";
        assert_eq!(title_and_paragraph(pic).0, "chi");
        assert_eq!(untag("Hono <b>fast</b>"), "Hono fast");
        let rst = "Flask\n=====\n\nFlask is a lightweight framework.\n";
        assert_eq!(
            title_and_paragraph(rst),
            ("Flask".into(), "Flask is a lightweight framework.".into())
        );
    }

    #[test]
    fn folders_count_files_and_extensions() {
        let files: Vec<String> = [
            "a.go",
            "b.go",
            "README.md",
            "web/x.ts",
            "web/y.ts",
            "web/z.css",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect();
        let f = folders(&files);
        assert_eq!(f[0], ("./".into(), 3, ".go 2, .md 1".into()));
        assert_eq!(f[1], ("web/".into(), 3, ".ts 2, .css 1".into()));
    }

    #[test]
    fn tests_are_found_by_common_names() {
        for p in [
            "mux_test.go",
            "tests/test_app.py",
            "src/a.test.ts",
            "spec/x_spec.rb",
            "pkg/__tests__/y.js",
        ] {
            assert!(is_test(p), "{p}");
        }
        for p in ["mux.go", "src/testament.ts", "contest.py"] {
            assert!(!is_test(p), "{p}");
        }
        let files: Vec<String> = ["a_test.go", "b_test.go", "x/c_test.go", "d.go"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert_eq!(
            test_folders(&files),
            vec![("./".to_string(), 2), ("x/".to_string(), 1)]
        );
    }
}
