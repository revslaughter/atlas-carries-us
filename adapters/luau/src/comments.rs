//! Comments: where each one sits in a file, and what Moonwave reads in it.
//!
//! Moonwave's own parser reads the tags, so the adapter accepts exactly what
//! Moonwave's site accepts. Every other comment is plain text.

use std::collections::BTreeMap;

use full_moon::tokenizer::{Token, TokenType};
use full_moon::visitors::Visitor;
use libmoonwave::error::Error;
use libmoonwave::source_file::SourceFile;
use serde_json::Value;

use crate::docs::dedent;

/// One comment as it stands in a file.
#[derive(Debug, Clone)]
pub struct Comment {
    /// The first line, counting from 1.
    pub line: usize,
    /// The last line.
    pub end_line: usize,
    /// The byte where the comment starts.
    pub start: usize,
    /// The byte after its end.
    pub end: usize,
    /// The text without the comment markers.
    pub text: String,
    /// Whether nothing but white space stands before it on its line.
    pub own_line: bool,
    /// Whether Moonwave reads it: `--[=[ … ]=]` or `---`.
    pub moonwave: bool,
    /// Whether it takes the block form.
    pub block: bool,
}

/// One doc comment that Moonwave parsed.
#[derive(Debug, Clone)]
pub struct Entry {
    /// The line below the comment, where the documented code starts.
    pub target_line: usize,
    /// The line where the comment starts.
    pub line: usize,
    /// The comment without its markers.
    pub raw: String,
    /// The class that holds the item, when the comment names it.
    pub within: Option<String>,
    /// Moonwave's own output for the item: its kind, name, text and tags.
    pub data: Value,
}

impl Entry {
    /// Returns a text field of Moonwave's output, or "".
    pub fn str(&self, key: &str) -> &str {
        self.data[key].as_str().unwrap_or("")
    }

    /// Reports whether Moonwave's output sets a flag, such as "private".
    pub fn flag(&self, key: &str) -> bool {
        self.data[key].as_bool().unwrap_or(false)
    }

    /// Returns a list of Moonwave's output, or an empty one.
    pub fn list(&self, key: &str) -> &[Value] {
        self.data[key].as_array().map_or(&[], Vec::as_slice)
    }
}

/// Collects every comment of a syntax tree.
struct Collector<'a> {
    /// The file's text.
    src: &'a str,
    /// The comments so far, in source order.
    out: Vec<Comment>,
}

impl Collector<'_> {
    /// Records one comment.
    fn add(&mut self, token: &Token, text: &str, moonwave: bool, block: bool) {
        let start = token.start_position().bytes();
        self.out.push(Comment {
            line: token.start_position().line(),
            end_line: token.end_position().line(),
            start,
            end: token.end_position().bytes(),
            text: text.to_string(),
            own_line: blank_before(self.src, start),
            moonwave,
            block,
        });
    }
}

impl Visitor for Collector<'_> {
    fn visit_multi_line_comment(&mut self, token: &Token) {
        if let TokenType::MultiLineComment { blocks, comment } = token.token_type() {
            self.add(token, comment, *blocks == 1, true);
        }
    }

    fn visit_single_line_comment(&mut self, token: &Token) {
        if let TokenType::SingleLineComment { comment } = token.token_type() {
            let doc = comment.starts_with('-') && comment.chars().any(|c| c != '-' && c != ' ');
            self.add(
                token,
                comment,
                doc && blank_before(self.src, token.start_position().bytes()),
                false,
            );
        }
    }
}

/// Reports whether only white space stands before a byte on its line.
pub fn blank_before(src: &str, byte: usize) -> bool {
    let line = src[..byte].rfind('\n').map_or(0, |i| i + 1);
    src[line..byte].trim().is_empty()
}

/// Lists the comments of a file in source order.
pub fn collect(ast: &full_moon::ast::Ast, src: &str) -> Vec<Comment> {
    let mut c = Collector {
        src,
        out: Vec::new(),
    };
    c.visit_ast(ast);
    c.out.sort_by_key(|x| x.start);
    c.out.dedup_by_key(|x| x.start);
    c.out
}

/// Reports whether a comment speaks to a tool, not to a reader: `--!strict`,
/// `-- stylua: ignore` or `-- selene: allow(…)`.
fn directive(text: &str) -> bool {
    let t = text.trim_start();
    text.starts_with('!')
        || ["stylua:", "selene:", "luacheck:", "@ts-"]
            .iter()
            .any(|p| t.starts_with(p))
}

/// Joins the lines of plain comments into text. Rules made of dashes drop
/// out, and so do the dashes that frame a line in a box.
fn plain_text(group: &[&Comment]) -> String {
    let mut lines = Vec::new();
    for c in group {
        if c.block {
            lines.push(dedent(c.text.trim_matches('\n')));
            continue;
        }
        let t = c.text.trim_end();
        let t = t.strip_suffix("--").map_or(t, str::trim_end);
        if t.chars().all(|x| "-=* ".contains(x)) {
            lines.push(String::new());
        } else {
            lines.push(t.strip_prefix(' ').unwrap_or(t).to_string());
        }
    }
    lines.join("\n").trim().to_string()
}

/// Finds the plain comment that ends on the line above `line`: a run of
/// lines without a gap. Returns the comment's first line and its text.
pub fn above(comments: &[Comment], line: usize) -> Option<(usize, String)> {
    let mut group: Vec<&Comment> = Vec::new();
    let mut next = line;
    for c in comments.iter().rev() {
        if c.end_line + 1 == next && c.own_line && !c.moonwave && !directive(&c.text) {
            if c.block && !group.is_empty() {
                break;
            }
            next = c.line;
            group.push(c);
            if c.block {
                break;
            }
        } else if c.end_line + 1 < next {
            break;
        }
    }
    group.reverse();
    let text = plain_text(&group);
    (!text.is_empty()).then_some((next, text))
}

/// Finds the plain comment that follows code on the same line.
pub fn beside(comments: &[Comment], line: usize) -> Option<String> {
    let c = comments
        .iter()
        .find(|c| c.line == line && !c.own_line && !directive(&c.text))?;
    let text = plain_text(&[c]);
    (!text.is_empty()).then_some(text)
}

/// Finds the plain comment that opens a file: the first run of lines, before
/// `first`, the line where the code starts. Returns the line below it and
/// its text.
pub fn opening(comments: &[Comment], first: usize) -> Option<(usize, String)> {
    let mut group: Vec<&Comment> = Vec::new();
    for c in comments {
        if c.line >= first || c.moonwave {
            break;
        }
        if directive(&c.text) {
            continue;
        }
        if group.last().is_some_and(|p| p.end_line + 1 < c.line) {
            break;
        }
        group.push(c);
    }
    let end = group.last()?.end_line + 1;
    let text = plain_text(&group);
    (!text.is_empty()).then_some((end, text))
}

/// What Moonwave's parser says about the comments of one file.
#[derive(Debug, Default)]
pub struct Reading {
    /// The comments that it reads.
    pub entries: Vec<Entry>,
    /// Its message for each comment that it refuses.
    pub problems: Vec<String>,
    /// How many of the entries stand inside a statement, such as above a
    /// field of a table. Moonwave's own site leaves those out.
    pub inside: usize,
}

/// Reads the Moonwave comments of a file with Moonwave's parser. A comment
/// that Moonwave skips and cannot read alone becomes a plain comment.
pub fn moonwave(src: &str, path: &str, comments: &mut [Comment]) -> Reading {
    let mut out = Reading::default();
    let mut plain = Vec::new();
    let groups = groups(comments);
    if groups.is_empty() {
        return out;
    }
    let mut found: BTreeMap<usize, Value> = BTreeMap::new();
    let mut refused = Vec::new();
    match parse(src, path) {
        Ok(entries) => found.extend(entries),
        // Moonwave drops a whole file for one bad comment. Read the comments
        // one by one instead, with the others blanked out.
        Err(_) => {
            for (i, g) in groups.iter().enumerate() {
                let alone = blank_others(src, &groups, i);
                match parse(&alone, path) {
                    Ok(entries) => found.extend(entries),
                    Err(why) => {
                        refused.push(g[0].start);
                        out.problems.push(format!("{path}:{}: {why}", g[0].line));
                    }
                }
            }
        }
    }
    for g in &groups {
        let target = g[g.len() - 1].end_line + 1;
        if refused.contains(&g[0].start) {
            continue;
        }
        let data = found.remove(&target).or_else(|| {
            // Moonwave looks at the comments above statements only. Read
            // this one without the code around it.
            let alone = parse(&blank_code(src, g), path).ok()?;
            let (_, data) = alone.into_iter().find(|(line, _)| *line == target)?;
            out.inside += 1;
            Some(data)
        });
        let Some(data) = data else {
            plain.extend(g.iter().map(|c| c.start));
            continue;
        };
        let raw = raw_text(g);
        let within = raw
            .lines()
            .find_map(|l| l.trim().strip_prefix("@within "))
            .map(|w| w.trim().to_string());
        out.entries.push(Entry {
            target_line: target,
            line: g[0].line,
            raw,
            within,
            data,
        });
    }
    for c in comments.iter_mut().filter(|c| plain.contains(&c.start)) {
        c.moonwave = false;
        if !c.block {
            c.text = c.text.trim_start_matches('-').to_string();
        }
    }
    out
}

/// Replaces everything but one Moonwave comment with spaces, so that its
/// position stays.
fn blank_code(src: &str, keep: &[&Comment]) -> String {
    let mut bytes = src.as_bytes().to_vec();
    for (i, b) in bytes.iter_mut().enumerate() {
        if *b != b'\n' && !keep.iter().any(|c| (c.start..c.end).contains(&i)) {
            *b = b' ';
        }
    }
    String::from_utf8(bytes).unwrap_or_default()
}

/// Groups the comments that Moonwave reads: each block alone, and each run
/// of `---` lines together.
fn groups(comments: &[Comment]) -> Vec<Vec<&Comment>> {
    let mut out: Vec<Vec<&Comment>> = Vec::new();
    for c in comments.iter().filter(|c| c.moonwave) {
        if let Some(g) = out.last_mut() {
            let last = g[g.len() - 1];
            if !c.block && !last.block && last.end_line + 1 == c.line {
                g.push(c);
                continue;
            }
        }
        out.push(vec![c]);
    }
    out
}

/// Returns the text of a Moonwave comment without its markers.
fn raw_text(group: &[&Comment]) -> String {
    let lines: Vec<&str> = group
        .iter()
        .map(|c| {
            if c.block {
                c.text.as_str()
            } else {
                c.text.strip_prefix('-').unwrap_or(&c.text)
            }
        })
        .collect();
    dedent(&lines.join("\n")).trim().to_string()
}

/// Replaces every Moonwave comment but one with spaces, so that all other
/// positions stay.
fn blank_others(src: &str, groups: &[Vec<&Comment>], keep: usize) -> String {
    let mut bytes = src.as_bytes().to_vec();
    for (i, g) in groups.iter().enumerate() {
        if i == keep {
            continue;
        }
        for c in g {
            for b in &mut bytes[c.start..c.end] {
                if *b != b'\n' {
                    *b = b' ';
                }
            }
        }
    }
    String::from_utf8(bytes).unwrap_or_default()
}

/// Runs Moonwave's parser on one file. Returns its output for each comment,
/// by the line below the comment, or the first message.
fn parse(src: &str, path: &str) -> Result<Vec<(usize, Value)>, String> {
    let message = |e: Error| match e {
        Error::ParseErrors(all) => all
            .into_iter()
            .map(|d| d.text)
            .next()
            .unwrap_or_else(|| "Moonwave refuses the comment".into()),
        _ => "the file does not parse".into(),
    };
    let file = SourceFile::from_str(src, 0, path.to_string()).map_err(message)?;
    let (entries, _) = file.parse().map_err(message)?;
    Ok(entries
        .iter()
        .filter_map(|e| serde_json::to_value(e).ok())
        .map(|v| (v["source"]["line"].as_u64().unwrap_or(0) as usize, v))
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Reads the comments of a piece of code.
    fn read(src: &str) -> Vec<Comment> {
        collect(&full_moon::parse(src).unwrap(), src)
    }

    #[test]
    fn plain_comments_join_their_lines() {
        let src = "--!strict\n-- Lends books.\n-- Two lines.\nlocal x = 1 -- Beside.\n";
        let c = read(src);
        assert_eq!(above(&c, 4), Some((2, "Lends books.\nTwo lines.".into())));
        assert_eq!(beside(&c, 4).as_deref(), Some("Beside."));
        assert_eq!(opening(&c, 4).unwrap().0, 4);
    }

    #[test]
    fn one_bad_moonwave_comment_leaves_the_others() {
        let src = "--[=[\n\t@class A\n]=]\nlocal A = {}\n--[=[\n\t@nonsense\n]=]\nfunction A.b() end\n---Runs it.\nfunction A.c() end\n";
        let got = moonwave(src, "a.luau", &mut read(src));
        let names: Vec<&str> = got.entries.iter().map(|e| e.str("name")).collect();
        assert_eq!(names, ["A", "c"]);
        assert_eq!(got.problems, ["a.luau:5: Unknown tag"]);
    }

    #[test]
    fn a_comment_inside_a_table_counts_although_moonwave_skips_it() {
        let src = "local A = {\n\t--[=[\n\t\t@prop b number\n\t\t@within A\n\t\tHow many.\n\t]=]\n\tb = 1,\n\t--- Not for Moonwave.\n\tc = 2,\n}\n";
        let mut c = read(src);
        let got = moonwave(src, "a.luau", &mut c);
        assert_eq!(got.inside, 1);
        assert_eq!(got.entries[0].str("name"), "b");
        assert_eq!(got.entries[0].target_line, 7);
        assert_eq!(above(&c, 9), Some((8, "Not for Moonwave.".into())));
    }
}
