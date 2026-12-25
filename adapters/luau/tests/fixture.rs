//! Runs the adapter on the invented lending library in `testdata/fixture` and
//! checks its output three ways: byte for byte against the golden file,
//! against `schema/atlas.schema.json`, and against named facts that read as
//! sentences.
//!
//! After a deliberate change, rewrite the golden file with
//! `UPDATE_GOLDEN=1 cargo test -p acu-adapter-luau`, and read the diff.

use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use acu_adapter_luau::extract;
use acu_adapter_luau::request::{PluginConfig, Request};
use serde_json::Value;

/// The adapter's folder.
fn here() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

/// Builds the request that reads the fixture with some plugins.
fn request(plugins: &[&str]) -> Request {
    Request {
        protocol: 1,
        root: here()
            .join("testdata/fixture")
            .to_string_lossy()
            .into_owned(),
        entry_points: plugins
            .iter()
            .map(|p| PluginConfig {
                plugin: p.to_string(),
                ..PluginConfig::default()
            })
            .collect(),
        ..Request::default()
    }
}

/// Runs the adapter on the fixture once, and keeps the document as JSON and
/// as text.
fn fixture() -> &'static (Value, String) {
    static RUN: OnceLock<(Value, String)> = OnceLock::new();
    RUN.get_or_init(|| {
        let mut doc =
            extract::run(request(extract::PLUGINS)).expect("the adapter reads the fixture");
        doc.meta.generated = "2000-01-01T00:00:00Z".into();
        let text = serde_json::to_string_pretty(&doc).unwrap() + "\n";
        (serde_json::from_str(&text).unwrap(), text)
    })
}

#[test]
fn output_matches_the_golden_file() {
    let (_, got) = fixture();
    let golden = here().join("testdata/golden/fixture.json");
    if std::env::var_os("UPDATE_GOLDEN").is_some() {
        std::fs::write(&golden, got).unwrap();
        return;
    }
    let want = std::fs::read_to_string(&golden).unwrap_or_else(|e| {
        panic!(
            "{e}: run UPDATE_GOLDEN=1 cargo test -p acu-adapter-luau to create {}",
            golden.display()
        )
    });
    if got != &want {
        let (g, w): (Vec<&str>, Vec<&str>) = (got.lines().collect(), want.lines().collect());
        for (i, (a, b)) in g.iter().zip(&w).enumerate() {
            assert_eq!(
                a,
                b,
                "the output differs from {} at line {} (run UPDATE_GOLDEN=1 cargo test -p acu-adapter-luau after a deliberate change)",
                golden.display(),
                i + 1
            );
        }
        panic!(
            "the output differs from {} in length: {} lines, want {}",
            golden.display(),
            g.len(),
            w.len()
        );
    }
}

#[test]
fn output_follows_the_schema() {
    let (doc, _) = fixture();
    let text = std::fs::read_to_string(
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../schema/atlas.schema.json"),
    )
    .unwrap();
    let schema: Value = serde_json::from_str(&text).unwrap();
    let validator = jsonschema::validator_for(&schema).unwrap();
    let errors: Vec<String> = validator
        .iter_errors(doc)
        .map(|e| format!("{}: {e}", e.instance_path()))
        .collect();
    assert!(
        errors.is_empty(),
        "the output breaks the schema:\n{}",
        errors.join("\n")
    );
}

/// Completes a short name such as `src/server/Log#Log` to an ID.
fn id(short: &str) -> String {
    format!("luau:lending/{short}")
}

/// Finds one symbol by its short name.
fn symbol(short: &str) -> &'static Value {
    let id = id(short);
    fixture().0["symbols"]
        .as_array()
        .unwrap()
        .iter()
        .find(|s| s["id"] == id.as_str())
        .unwrap_or_else(|| panic!("the map lacks the symbol {id}"))
}

/// Checks that an edge stands on the map.
fn edge(from: &str, kind: &str, to: &str, confidence: &str) {
    let (a, b) = (id(from), id(to));
    let found = fixture().0["edges"].as_array().unwrap().iter().any(|e| {
        e["from"] == a.as_str()
            && e["to"] == b.as_str()
            && e["kind"] == kind
            && e["confidence"] == confidence
    });
    assert!(found, "{a} should have a {confidence} edge {kind} to {b}");
}

/// Checks that an entry point stands on the map with its handler.
fn entry(entry: &str, handler: &str) {
    let points = fixture().0["entryPoints"].as_array().unwrap();
    let e = points
        .iter()
        .find(|e| e["id"] == entry)
        .unwrap_or_else(|| panic!("the map lacks the entry point {entry}"));
    assert_eq!(e["handler"], id(handler).as_str(), "the handler of {entry}");
}

#[test]
fn calls_cross_every_kind_of_require() {
    let borrow = "src/shared/Library#Library.borrow";
    // WaitForChild on a package, script.Parent, and an alias of .luaurc.
    edge(borrow, "calls", "packages/clock/init#Clock.today", "exact");
    edge(
        borrow,
        "calls",
        "src/shared/store/Store#Store.find",
        "exact",
    );
    // game:GetService and dots, through a table that a module returns.
    let desk = "src/server/Desk.server#Desk";
    edge(desk, "calls", "src/server/Log#Log.flush", "exact");
    edge(
        "src/client/init.client#client",
        "calls",
        "src/shared/plural#plural",
        "exact",
    );
}

#[test]
fn a_method_call_follows_the_type_of_its_object() {
    edge(
        "src/server/Desk.server#onBorrow",
        "calls",
        "src/shared/Library#Library.borrow",
        "exact",
    );
    edge(
        "src/shared/Library#Library.borrow",
        "calls",
        "src/shared/Library#Data.onLend",
        "exact",
    );
}

#[test]
fn a_metatable_makes_a_subclass() {
    let loud = "src/shared/store/LoudStore#LoudStore";
    edge(loud, "extends", "src/shared/store/Store#Store", "exact");
    edge(
        "src/shared/store/LoudStore#LoudStore.find",
        "overrides",
        "src/shared/store/Store#Store.find",
        "exact",
    );
}

#[test]
fn moonwave_types_give_heuristic_edges() {
    edge(
        "src/shared/store/Store#Store.new",
        "param_type",
        "src/shared/store/Store#Store.Options",
        "heuristic",
    );
}

#[test]
fn moonwave_comments_fill_the_docs() {
    let borrow = symbol("src/shared/Library#Library.borrow");
    assert_eq!(borrow["doc"]["format"], "moonwave");
    assert_eq!(
        borrow["doc"]["summary"],
        "Lends a book, unless a rule refuses."
    );
    assert_eq!(borrow["doc"]["returns"], "Nothing when the loan holds.");
    let words: Vec<&str> = borrow["modifiers"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(Value::as_str)
        .collect();
    assert_eq!(words, ["server", "yields"]);
    let find = symbol("src/shared/store/Store#Store.find");
    assert!(
        find["doc"]["deprecated"]
            .as_str()
            .unwrap()
            .contains("sym:luau:lending/src/shared/Library#Library.borrow"),
        "the link in @deprecated should reach Library.borrow"
    );
    let add = symbol("src/shared/store/Store#Store.add");
    assert_eq!(add["doc"]["since"], "v0.2.0");
    assert_eq!(add["doc"]["throws"][0]["type"], "\"full\"");
}

#[test]
fn moonwave_comments_in_tables_and_scripts_find_their_symbols() {
    let fee = symbol("src/shared/data/Rules#Rules.fee");
    assert_eq!(fee["doc"]["summary"], "What a late reader pays.");
    let desk = symbol("src/server/Desk.server#Desk");
    assert_eq!(desk["doc"]["format"], "moonwave");
    assert_eq!(desk["modifiers"][0], "server");
    let table = &desk["doc"]["description"][1];
    assert_eq!(table["type"], "list");
    assert_eq!(table["items"][1], "`Count`: Client to server.");
}

#[test]
fn a_private_property_does_not_count_as_exported() {
    let books = symbol("src/shared/store/Store#Store.books");
    assert_ne!(books["exported"], true);
}

#[test]
fn plain_comments_serve_where_moonwave_has_none() {
    let tags = symbol("src/shared/Types#Book.tags");
    assert_eq!(tags["doc"]["format"], "plain");
    assert_eq!(tags["doc"]["summary"], "Words that readers search for.");
}

#[test]
fn a_type_beside_a_table_of_the_same_name_keeps_its_own_id() {
    let t = symbol("src/shared/Library#Library@src/shared/Library.luau:32");
    assert_eq!(t["kind"], "type_alias");
    assert_eq!(symbol("src/shared/Library#Library")["kind"], "class");
}

#[test]
fn scripts_remotes_and_loops_start_the_code() {
    let desk = "src/server/Desk.server#Desk";
    entry("job:ServerScriptService.Server.Desk", desk);
    entry("job:RunService.Heartbeat", desk);
    entry("message:Count.OnServerInvoke", desk);
    entry(
        "message:Borrow.OnServerEvent",
        "src/server/Desk.server#onBorrow",
    );
    entry(
        "message:Borrow.OnClientEvent",
        "src/client/init.client#client",
    );
}

#[test]
fn both_styles_of_test_show_what_they_use() {
    let tests = &fixture().0["tests"];
    let name = |short: &str| {
        tests[id(short)][0]["name"]
            .as_str()
            .unwrap_or("")
            .to_string()
    };
    assert_eq!(
        name("src/shared/Library#Library.borrow"),
        "tests/library.spec.luau: refuses a missing book"
    );
    assert_eq!(
        name("src/shared/store/Store#Store.find"),
        "tests/store.spec.luau: Store / finds a book"
    );
}

#[test]
fn every_edge_and_reference_points_at_something() {
    let doc = &fixture().0;
    let list = |key: &str| doc[key].as_array().unwrap().iter();
    let known: std::collections::BTreeSet<&str> = list("containers")
        .chain(list("symbols"))
        .filter_map(|x| x["id"].as_str())
        .collect();
    let count = list("containers").count() + list("symbols").count();
    assert_eq!(known.len(), count, "two things share an ID");
    for e in list("edges") {
        for end in ["from", "to"] {
            let id = e[end].as_str().unwrap();
            assert!(known.contains(id), "an edge names the unknown ID {id}");
        }
    }
    for s in list("symbols") {
        let parent = s["parent"].as_str().unwrap();
        assert!(known.contains(parent), "{} has no parent", s["id"]);
    }
}

#[test]
fn an_unknown_plugin_fails_and_names_the_known_ones() {
    let e = extract::run(request(&["axum"])).unwrap_err().to_string();
    assert!(e.contains("axum") && e.contains("roblox-remote"), "{e}");
}
