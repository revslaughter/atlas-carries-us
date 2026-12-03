//! Checks that acu removes `ACU_TOKEN` from its environment at start, for
//! every command, so the adapters that it starts never inherit the session
//! token (issue #42). It runs the built acu with an adapter command that
//! reports the variable.

#![cfg(unix)]

use std::io::{BufRead, BufReader};
use std::process::Command;

/// Runs `acu extract` and `acu mcp` with `ACU_TOKEN` set and an adapter
/// that prints the variable, then checks that the adapter saw none. `acu
/// mcp` runs its adapters in a background thread, so the test keeps its
/// standard input open until acu reports that the probe adapter failed.
#[test]
fn an_adapter_never_sees_the_session_token() {
    let dir = tempfile::tempdir().unwrap();
    let token = "0123456789abcdef0123456789abcdef-env-test";
    std::fs::write(
        dir.path().join("atlas.yaml"),
        "version: 1\nproject:\n  name: Token test\nlanguages:\n  - adapter: go\n    root: .\n    command: [sh, -c, 'echo \"probe: ACU_TOKEN=${ACU_TOKEN:-unset}\" >&2; exit 3']\n",
    )
    .unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_acu"))
        .args(["extract", "-c", "atlas.yaml", "-o", "out.json"])
        .current_dir(dir.path())
        .env("ACU_TOKEN", token)
        .stdin(std::process::Stdio::null())
        .output()
        .unwrap();
    let err = String::from_utf8_lossy(&out.stderr);
    assert!(
        !out.status.success(),
        "extract: the probe adapter fails on purpose"
    );
    assert!(err.contains("probe: ACU_TOKEN=unset"), "extract: {err}");
    assert!(!err.contains(token), "extract: {err}");

    let mut child = Command::new(env!("CARGO_BIN_EXE_acu"))
        .args(["mcp", "-c", "atlas.yaml", "--no-cache"])
        .current_dir(dir.path())
        .env("ACU_TOKEN", token)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .unwrap();
    let stdin = child.stdin.take();
    let stderr = child.stderr.take().unwrap();
    let mut err = String::new();
    for line in BufReader::new(stderr).lines() {
        let line = line.unwrap();
        err.push_str(&line);
        err.push('\n');
        if line.contains("the adapters failed") {
            break;
        }
    }
    drop(stdin);
    let _ = child.kill();
    let _ = child.wait();
    assert!(err.contains("the adapters failed"), "mcp: {err}");
    assert!(err.contains("probe: ACU_TOKEN=unset"), "mcp: {err}");
    assert!(!err.contains(token), "mcp: {err}");
}
