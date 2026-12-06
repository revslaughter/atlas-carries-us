#!/usr/bin/env bash
# Runs the Rust adapter's own checks: the pinned nightly's tools answer,
# then rustfmt, clippy with warnings as errors, and the tests (golden file,
# schema validation, named facts). scripts/check.sh runs it; run it alone
# from any folder. scripts/check.sh also builds the adapter in release mode
# beside acu.
set -euo pipefail
cd "$(dirname "$0")/../.."

# The adapter runs rustdoc and rust-analyzer from the nightly that
# src/toolchain.rs names.
nightly=$(sed -nE 's/^pub const NIGHTLY: &str = "([^"]+)";$/\1/p' adapters/rust/src/toolchain.rs)
rustup run "$nightly" rustdoc --version
rustup run "$nightly" rust-analyzer --version

cargo fmt -p acu-adapter-rust --check
cargo clippy -p acu-adapter-rust --all-targets -- -D warnings
# Without a nightly, the fixture tests check nothing outside CI; CI=1 makes
# them fail instead.
CI=${CI:-1} cargo test -p acu-adapter-rust
