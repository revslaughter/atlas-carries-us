#!/usr/bin/env bash
# Runs the Luau adapter's own checks: rustfmt, clippy with warnings as
# errors, and the tests (golden file, schema validation, named facts). Then
# acu maps the fixture and RbxUtil, and each map must match its count
# snapshot. scripts/check.sh runs it; run it alone from any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

cargo fmt -p acu-adapter-luau --check
cargo clippy -p acu-adapter-luau --all-targets -- -D warnings
cargo test -p acu-adapter-luau

# acu embeds the viewer, so a fresh checkout builds the viewer first.
[[ -f viewer/dist/index.html ]] || npm run build -w viewer
cargo build --release -p atlas-carries-us -p acu-adapter-luau
git submodule update --init --checkout --depth 1 corpus/luau/rbxutil

mkdir -p out
for example in lending-luau rbxutil; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
