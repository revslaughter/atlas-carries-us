//! Markdown in the normal form of `docs/schema.md`, section 8. The text of a
//! comment turns into blocks, and inline text into the inline subset. A
//! resolver that the caller passes in turns Moonwave links (`[Library]`,
//! `[Library:borrow]`) and code spans into symbol IDs.
//!
//! The rules follow the Rust adapter's `docs.rs`, plus the admonitions
//! (`:::tip`) that Moonwave's site draws.

use std::collections::HashMap;

use crate::schema::{Block, Doc};

/// Turns a link target or a code span as written (`Library`,
/// `Library:borrow`) into `sym:<id>`. `None` means that the text names no
/// symbol. The flag tells a code span from a link.
pub type Resolver<'a> = &'a dyn Fn(&str, bool) -> Option<String>;

/// Abbreviations whose period ends no sentence.
const ABBREVIATIONS: &[&str] = &[
    "e.g.", "i.e.", "etc.", "vs.", "cf.", "approx.", "Mr.", "Ms.", "Dr.", "No.",
];

/// Turns the Markdown of a comment into a doc: its raw text, summary and
/// blocks. The caller fills the other fields.
pub fn normalise(raw: &str, body: &str, format: &str, resolve: Resolver) -> Doc {
    let (text, refs) = split_references(&admonitions(body.trim()));
    let ctx = Context { resolve, refs };
    let summary = text
        .split("\n\n")
        .map(str::trim)
        .find(|p| !p.is_empty() && !starts_block(p))
        .map(|p| ctx.inline(&first_sentence(&before_block(p))))
        .unwrap_or_default();
    Doc {
        raw: raw.trim().to_string(),
        format: format.into(),
        summary,
        description: ctx.blocks(&text),
        ..Doc::default()
    }
}

/// Turns one line of Markdown into the inline subset.
pub fn inline(text: &str, resolve: Resolver) -> String {
    let refs = HashMap::new();
    Context { resolve, refs }.inline(text)
}

/// Cuts a paragraph before the first line that starts another block, such as
/// a code fence without a blank line above it.
fn before_block(p: &str) -> String {
    p.lines()
        .take_while(|l| !starts_block(l))
        .collect::<Vec<_>>()
        .join("\n")
}

/// Rewrites admonitions: `:::tip Title` becomes a line in bold, and the
/// closing `:::` goes away. The text between them stays.
fn admonitions(md: &str) -> String {
    let mut out: Vec<String> = Vec::new();
    let mut fence = false;
    for line in md.lines() {
        let t = line.trim();
        if t.starts_with("```") || t.starts_with("~~~") {
            fence = !fence;
        }
        match t.strip_prefix(":::") {
            Some(rest) if !fence => {
                let rest = rest.trim_start_matches(':').trim();
                let (word, title) = rest.split_once(' ').unwrap_or((rest, ""));
                out.push(String::new());
                if !word.is_empty() {
                    let mut cs = word.chars();
                    let first = cs.next().map(|c| c.to_ascii_uppercase());
                    let word: String = first.into_iter().chain(cs).collect();
                    let title = title.trim();
                    out.push(if title.is_empty() {
                        format!("**{word}**")
                    } else {
                        format!("**{word}: {title}**")
                    });
                    out.push(String::new());
                }
            }
            _ => out.push(line.to_string()),
        }
    }
    out.join("\n")
}

/// Reports whether a paragraph starts a block other than running text: a
/// heading, a fence, a list or a quote.
fn starts_block(p: &str) -> bool {
    let t = p.trim_start();
    t.starts_with('#')
        || t.starts_with("```")
        || t.starts_with("~~~")
        || t.starts_with('>')
        || list_item(t).is_some()
}

/// Holds what inline text needs: the resolver and the reference definitions.
struct Context<'a> {
    /// Resolves link targets and code spans.
    resolve: Resolver<'a>,
    /// Maps a reference label, in lower case, to its destination.
    refs: HashMap<String, String>,
}

/// Takes the reference definitions (`[label]: target`) out of a comment.
fn split_references(raw: &str) -> (String, HashMap<String, String>) {
    let mut refs = HashMap::new();
    let mut kept = Vec::new();
    let mut fence = false;
    for line in raw.lines() {
        let t = line.trim_start();
        if t.starts_with("```") || t.starts_with("~~~") {
            fence = !fence;
        }
        if !fence && t.starts_with('[') {
            if let Some(end) = t.find("]:") {
                let label = &t[1..end];
                let dest = t[end + 2..].split_whitespace().next().unwrap_or("");
                if !label.is_empty() && !dest.is_empty() && !label.contains(']') {
                    refs.insert(
                        label.to_lowercase(),
                        dest.trim_matches(['<', '>']).to_string(),
                    );
                    continue;
                }
            }
        }
        kept.push(line);
    }
    (kept.join("\n"), refs)
}

/// Escapes the characters that the inline subset gives meaning to.
pub fn escape_inline(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        if matches!(c, '\\' | '`' | '*' | '[' | ']') {
            out.push('\\');
        }
        out.push(c);
    }
    out
}

/// Encodes the characters that would end a link target early.
fn escape_url(u: &str) -> String {
    u.replace('(', "%28")
        .replace(')', "%29")
        .replace(' ', "%20")
}

/// Reports whether a link destination names a web page or a mail address.
fn is_url(d: &str) -> bool {
    d.starts_with("http://") || d.starts_with("https://") || d.starts_with("mailto:")
}

/// Finds the character that closes the bracket at `open`, skipping code
/// spans and escapes. Returns its index.
fn close_bracket(s: &[char], open: usize, (o, c): (char, char)) -> Option<usize> {
    let mut depth = 0;
    let mut i = open;
    while i < s.len() {
        match s[i] {
            '\\' => i += 1,
            '`' => {
                let n = s[i..].iter().take_while(|&&x| x == '`').count();
                let mut j = i + n;
                while j < s.len() {
                    let m = s[j..].iter().take_while(|&&x| x == '`').count();
                    if m == n {
                        break;
                    }
                    j += m.max(1);
                }
                i = j + n - 1;
            }
            x if x == o => depth += 1,
            x if x == c => {
                depth -= 1;
                if depth == 0 {
                    return Some(i);
                }
            }
            _ => {}
        }
        i += 1;
    }
    None
}

impl Context<'_> {
    /// Turns a link destination into a target of the inline subset.
    fn target(&self, dest: &str) -> Option<String> {
        if is_url(dest) {
            return Some(escape_url(dest));
        }
        (self.resolve)(dest, false).map(|t| escape_url(&t))
    }

    /// Writes one link: its label, and its target when one resolves.
    fn link(&self, label: &str, target: Option<String>) -> String {
        let shown = self.inline(label);
        match target {
            Some(t) => format!("[{shown}]({t})"),
            None => shown,
        }
    }

    /// Writes Markdown inline text in the inline subset.
    pub fn inline(&self, md: &str) -> String {
        let joined: String = md.split_whitespace().collect::<Vec<_>>().join(" ");
        let s: Vec<char> = joined.chars().collect();
        let mut out = String::new();
        let mut i = 0;
        while i < s.len() {
            let c = s[i];
            if c == '\\' && i + 1 < s.len() && "\\`*_{}[]()#+-.!<>|~".contains(s[i + 1]) {
                out.push_str(&escape_inline(&s[i + 1].to_string()));
                i += 2;
                continue;
            }
            if c == '`' {
                let n = s[i..].iter().take_while(|&&x| x == '`').count();
                let rest: String = s[i + n..].iter().collect();
                let ticks = "`".repeat(n);
                if let Some(j) = rest.find(&ticks) {
                    let code = rest[..j].trim().replace('`', "'");
                    match (self.resolve)(&code, true) {
                        Some(t) => out.push_str(&format!("[`{code}`]({})", escape_url(&t))),
                        None => out.push_str(&format!("`{code}`")),
                    }
                    i += n + rest[..j].chars().count() + n;
                    continue;
                }
            }
            if c == '[' {
                if let Some(end) = close_bracket(&s, i, ('[', ']')) {
                    let label: String = s[i + 1..end].iter().collect();
                    let next = s.get(end + 1).copied();
                    if next == Some('(') {
                        if let Some(close) = close_bracket(&s, end + 1, ('(', ')')) {
                            let inner: String = s[end + 2..close].iter().collect();
                            let dest = inner
                                .split_whitespace()
                                .next()
                                .unwrap_or("")
                                .trim_matches(['<', '>']);
                            out.push_str(&self.link(&label, self.target(dest)));
                            i = close + 1;
                            continue;
                        }
                    }
                    if next == Some('[') {
                        if let Some(close) = close_bracket(&s, end + 1, ('[', ']')) {
                            let r: String = s[end + 2..close].iter().collect();
                            let key = if r.is_empty() { label.clone() } else { r };
                            let target = match self.refs.get(&key.to_lowercase()) {
                                Some(d) => self.target(d),
                                None => self.target(&key),
                            };
                            out.push_str(&self.link(&label, target));
                            i = close + 1;
                            continue;
                        }
                    }
                    let target = match self.refs.get(&label.to_lowercase()) {
                        Some(d) => self.target(d).or(Some(String::new())),
                        None => self.target(&label),
                    };
                    if let Some(t) = target {
                        out.push_str(&self.link(&label, Some(t).filter(|t| !t.is_empty())));
                    } else {
                        out.push_str("\\[");
                        out.push_str(&self.inline(&label));
                        out.push_str("\\]");
                    }
                    i = end + 1;
                    continue;
                }
            }
            if c == '<' {
                let rest: String = s[i + 1..].iter().collect();
                if let Some(j) = rest.find('>') {
                    let u = &rest[..j];
                    if is_url(u) && !u.contains(char::is_whitespace) {
                        out.push_str(&format!("[{}]({})", escape_inline(u), escape_url(u)));
                        i += j + 2;
                        continue;
                    }
                }
            }
            if c == 'h' && (i == 0 || s[i - 1] == ' ' || s[i - 1] == '(') {
                let rest: String = s[i..].iter().collect();
                if rest.starts_with("http://") || rest.starts_with("https://") {
                    let mut u: String = rest
                        .chars()
                        .take_while(|c| !c.is_whitespace() && !"<>()".contains(*c))
                        .collect();
                    while u.ends_with(['.', ',', ';', ':', '!', '?', '\'', '"']) {
                        u.pop();
                    }
                    out.push_str(&format!("[{}]({})", escape_inline(&u), escape_url(&u)));
                    i += u.chars().count();
                    continue;
                }
            }
            if c == '*' || c == '_' {
                let strong = s.get(i + 1) == Some(&c);
                let n = if strong { 2 } else { 1 };
                let word_start = c == '*' || i == 0 || s[i - 1] == ' ' || s[i - 1] == '(';
                let next = s.get(i + n).copied();
                if word_start && next.is_some_and(|x| x != ' ' && x != c) {
                    let mark: String = std::iter::repeat_n(c, n).collect();
                    let rest: String = s[i + n..].iter().collect();
                    if let Some(j) = rest.find(&mark) {
                        let jc = rest[..j].chars().count();
                        let after = s.get(i + n + jc + n).copied();
                        let before = s[i + n + jc - 1];
                        if jc > 0
                            && before != ' '
                            && (c == '*' || after.is_none_or(|a| " ).,;:!?".contains(a)))
                        {
                            let inner = self.inline(&rest[..j]);
                            out.push_str(&if strong {
                                format!("**{inner}**")
                            } else {
                                format!("*{inner}*")
                            });
                            i += n + jc + n;
                            continue;
                        }
                    }
                }
            }
            out.push_str(&escape_inline(&c.to_string()));
            i += 1;
        }
        out.trim().to_string()
    }

    /// Turns Markdown into blocks.
    pub fn blocks(&self, md: &str) -> Vec<Block> {
        let mut b = Builder::default();
        let lines: Vec<&str> = md.lines().collect();
        let mut i = 0;
        let mut last_blank = true;
        while i < lines.len() {
            let line = lines[i];
            if line.trim().is_empty() {
                if !b.para.is_empty() || !b.quote.is_empty() {
                    b.flush(self);
                }
                last_blank = true;
                i += 1;
                continue;
            }
            let t = line.trim_start();
            let fence = ["```", "~~~"].into_iter().find(|f| t.starts_with(f));
            if let Some(f) = fence {
                b.flush(self);
                let info = t.trim_start_matches(f.chars().next().unwrap_or('`')).trim();
                let language = fence_language(info);
                let mut body = Vec::new();
                i += 1;
                while i < lines.len() && !lines[i].trim_start().starts_with(f) {
                    body.push(lines[i]);
                    i += 1;
                }
                let code = code_text(&body);
                if !code.is_empty() {
                    b.out.push(code_block(code, language));
                }
                last_blank = false;
                i += 1;
                continue;
            }
            if last_blank
                && b.list.is_none()
                && (line.starts_with("    ") || line.starts_with('\t'))
            {
                b.flush(self);
                let mut body = vec![line];
                while i + 1 < lines.len()
                    && (lines[i + 1].starts_with("    ")
                        || lines[i + 1].starts_with('\t')
                        || lines[i + 1].trim().is_empty())
                {
                    i += 1;
                    body.push(lines[i]);
                }
                let code = code_text(&body);
                if !code.is_empty() {
                    b.out.push(code_block(code, "luau".into()));
                }
                last_blank = false;
                i += 1;
                continue;
            }
            if let Some((level, text)) = heading(line) {
                b.flush(self);
                b.out.push(Block {
                    kind: "heading".into(),
                    level,
                    text: self.inline(text),
                    ..Block::default()
                });
                last_blank = false;
                i += 1;
                continue;
            }
            if t.starts_with('|') && lines.get(i + 1).is_some_and(|l| table_rule(l)) {
                b.flush(self);
                let heads = table_cells(t);
                let mut items = Vec::new();
                i += 2;
                while i < lines.len() && lines[i].trim_start().starts_with('|') {
                    items.push(self.inline(&table_row(&heads, &table_cells(lines[i]))));
                    i += 1;
                }
                b.out.push(Block {
                    kind: "list".into(),
                    ordered: Some(false),
                    items,
                    ..Block::default()
                });
                last_blank = false;
                continue;
            }
            if let Some((ordered, text)) = list_item(t) {
                if !b.para.is_empty() || !b.quote.is_empty() {
                    b.flush(self);
                }
                b.list
                    .get_or_insert((ordered, Vec::new()))
                    .1
                    .push(text.to_string());
                last_blank = false;
                i += 1;
                continue;
            }
            if let Some(q) = t.strip_prefix('>') {
                if b.para.is_empty() && b.list.is_none() {
                    b.quote.push(q.trim().to_string());
                    last_blank = false;
                    i += 1;
                    continue;
                }
            }
            if let Some((_, items)) = b.list.as_mut() {
                if !last_blank || line.starts_with("  ") {
                    if let Some(last) = items.last_mut() {
                        last.push(' ');
                        last.push_str(line.trim());
                    }
                    last_blank = false;
                    i += 1;
                    continue;
                }
                b.flush(self);
            }
            b.para.push(line.trim().to_string());
            last_blank = false;
            i += 1;
        }
        b.flush(self);
        b.out
    }
}

/// Reports whether a line parts the head of a table from its rows.
fn table_rule(line: &str) -> bool {
    let t = line.trim();
    t.starts_with('|') && t.contains('-') && t.chars().all(|c| "|-: ".contains(c))
}

/// Splits a row of a table into its cells. A bar inside a code span or
/// after a backslash stays in its cell.
fn table_cells(line: &str) -> Vec<String> {
    let t = line.trim();
    let t = t.strip_prefix('|').unwrap_or(t);
    let mut cells = vec![String::new()];
    let (mut code, mut escaped) = (false, false);
    for c in t.chars() {
        if c == '|' && escaped {
            cells.last_mut().unwrap().pop();
        } else if c == '|' && !code {
            cells.push(String::new());
            continue;
        }
        code ^= c == '`';
        escaped = c == '\\';
        cells.last_mut().unwrap().push(c);
    }
    let mut cells: Vec<String> = cells.iter().map(|c| c.trim().to_string()).collect();
    if cells.last().is_some_and(String::is_empty) {
        cells.pop();
    }
    cells
}

/// Writes a row of a table as one item of a list, since the data format has
/// no table. From the third column on, the head names the cell.
fn table_row(heads: &[String], cells: &[String]) -> String {
    let mut out = cells.first().cloned().unwrap_or_default();
    for (i, c) in cells
        .iter()
        .enumerate()
        .skip(1)
        .filter(|(_, c)| !c.is_empty())
    {
        match heads.get(i) {
            _ if i == 1 => out.push_str(&format!(": {c}")),
            Some(h) if !h.is_empty() => out.push_str(&format!("; {h}: {c}")),
            _ => out.push_str(&format!("; {c}")),
        }
    }
    out
}

/// Collects blocks while `blocks` reads the lines.
#[derive(Default)]
struct Builder {
    /// The blocks so far.
    out: Vec<Block>,
    /// The lines of the paragraph in progress.
    para: Vec<String>,
    /// The lines of the quote in progress.
    quote: Vec<String>,
    /// The list in progress: whether it counts, and its items.
    list: Option<(bool, Vec<String>)>,
}

impl Builder {
    /// Ends the paragraph, quote or list in progress.
    fn flush(&mut self, ctx: &Context) {
        if !self.para.is_empty() {
            self.out.push(Block {
                kind: "paragraph".into(),
                text: ctx.inline(&self.para.join(" ")),
                ..Block::default()
            });
        }
        if !self.quote.is_empty() {
            self.out.push(Block {
                kind: "quote".into(),
                text: ctx.inline(&self.quote.join(" ")),
                ..Block::default()
            });
        }
        if let Some((ordered, items)) = self.list.take() {
            self.out.push(Block {
                kind: "list".into(),
                ordered: Some(ordered),
                items: items.iter().map(|t| ctx.inline(t)).collect(),
                ..Block::default()
            });
        }
        self.para.clear();
        self.quote.clear();
    }
}

/// Makes a code block.
fn code_block(code: String, language: String) -> Block {
    Block {
        kind: "code".into(),
        code,
        language,
        ..Block::default()
    }
}

/// Reads a heading line: `# Errors` gives level 1 and "Errors".
fn heading(line: &str) -> Option<(u32, &str)> {
    let indent = line.len() - line.trim_start_matches(' ').len();
    if indent > 3 {
        return None;
    }
    let t = &line[indent..];
    let level = t.chars().take_while(|&c| c == '#').count();
    if level == 0 || level > 6 {
        return None;
    }
    let rest = &t[level..];
    if !rest.starts_with(' ') && !rest.is_empty() {
        return None;
    }
    Some((level as u32, rest.trim().trim_end_matches('#').trim()))
}

/// Reads a list item: `- text`, `* text`, `+ text` or `1. text`. Returns
/// whether the list counts, and the item's text.
fn list_item(t: &str) -> Option<(bool, &str)> {
    for m in ["- ", "* ", "+ "] {
        if let Some(rest) = t.strip_prefix(m) {
            return Some((false, rest.trim()));
        }
    }
    let digits = t.chars().take_while(char::is_ascii_digit).count();
    if digits > 0 {
        let rest = &t[digits..];
        if let Some(r) = rest.strip_prefix(". ").or_else(|| rest.strip_prefix(") ")) {
            return Some((true, r.trim()));
        }
    }
    None
}

/// Reads a fence's info string. A block without a language counts as Luau.
fn fence_language(info: &str) -> String {
    match info.split([',', ' ', '\t', '{']).find(|w| !w.is_empty()) {
        Some("lua") | None => "luau".into(),
        Some(w) => w.to_string(),
    }
}

/// Joins the lines of a code block and removes their common indent.
fn code_text(lines: &[&str]) -> String {
    dedent(&lines.join("\n"))
        .trim_end()
        .trim_start_matches('\n')
        .to_string()
}

/// Removes the indent that every line of a text shares.
pub fn dedent(s: &str) -> String {
    let indent = s
        .lines()
        .filter(|l| !l.trim().is_empty())
        .map(|l| l.len() - l.trim_start().len())
        .min()
        .unwrap_or(0);
    s.lines()
        .map(|l| {
            if l.len() >= indent {
                &l[indent..]
            } else {
                l.trim_start()
            }
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// Returns the first sentence of a paragraph of Markdown. A sentence ends at
/// ".", "!" or "?" before a space, outside code and links.
pub fn first_sentence(md: &str) -> String {
    let s: String = md.split_whitespace().collect::<Vec<_>>().join(" ");
    let chars: Vec<char> = s.chars().collect();
    let mut depth = 0;
    let mut code = false;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '\\' {
            i += 2;
            continue;
        }
        if c == '`' {
            code = !code;
        }
        if !code {
            if matches!(c, '[' | '{' | '(') {
                depth += 1;
            } else if matches!(c, ']' | '}' | ')') && depth > 0 {
                depth -= 1;
            } else if depth == 0
                && matches!(c, '.' | '!' | '?')
                && (i + 1 == chars.len() || chars[i + 1] == ' ')
            {
                let head: String = chars[..=i].iter().collect();
                let last_word = head.rsplit(' ').next().unwrap_or("");
                let initial =
                    last_word.len() == 2 && last_word.starts_with(|x: char| x.is_ascii_uppercase());
                if c != '.' || !(ABBREVIATIONS.contains(&last_word) || initial) {
                    return head;
                }
            }
        }
        i += 1;
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Resolves `Library` and `Library:borrow` for the tests.
    fn resolve(t: &str, _code: bool) -> Option<String> {
        match t {
            "Library" => Some("sym:luau:lending/Library#Library".into()),
            "Library:borrow" => Some("sym:luau:lending/Library#Library.borrow".into()),
            _ => None,
        }
    }

    /// Normalises a comment with the test resolver.
    fn doc(raw: &str) -> Doc {
        normalise(raw, raw, "moonwave", &resolve)
    }

    #[test]
    fn moonwave_links_and_code_spans_become_symbol_links() {
        let d = doc("Lends with [Library:borrow] or `Library`. Not [x] or `y`.");
        assert_eq!(
            d.description[0].text,
            "Lends with [Library:borrow](sym:luau:lending/Library#Library.borrow) or [`Library`](sym:luau:lending/Library#Library). Not \\[x\\] or `y`."
        );
    }

    #[test]
    fn a_fence_without_a_blank_line_stays_out_of_the_summary() {
        let d = doc("For example\n```lua\nprint(1)\n```");
        assert_eq!(d.summary, "For example");
        assert_eq!(d.description[1].code, "print(1)");
        assert_eq!(d.description[1].language, "luau");
    }

    #[test]
    fn a_table_becomes_a_list_of_its_rows() {
        let d = doc("Sets these.\n\n| Name | Values | Unit |\n| --- | :-- | --- |\n| `A` | `x|y` | days |\n| B | 2 | |\n");
        assert_eq!(d.summary, "Sets these.");
        assert_eq!(d.description[1].kind, "list");
        assert_eq!(d.description[1].items, ["`A`: `x|y`; Unit: days", "B: 2"]);
    }

    #[test]
    fn admonitions_keep_their_text() {
        let d = doc("A book.\n\n:::tip Fast\nUse it.\n:::\nMore.");
        let texts: Vec<&str> = d.description.iter().map(|b| b.text.as_str()).collect();
        assert_eq!(texts, ["A book.", "**Tip: Fast**", "Use it.", "More."]);
    }

    #[test]
    fn sentences_end_outside_code() {
        assert_eq!(first_sentence("Uses `a.b`. Next"), "Uses `a.b`.");
        assert_eq!(
            first_sentence("Lends, e.g. a novel. More"),
            "Lends, e.g. a novel."
        );
    }
}
