#!/usr/bin/env bash
# Runs every check that CI runs: pinned versions, formatting, lints, unit
# tests, each adapter's own checks (adapters/*/check.sh, with its golden
# file), the end-to-end smoke test on each example, the MCP server's tools,
# and this project's own map, whose docs must stay complete.
#
#   scripts/check.sh           everything
#   scripts/check.sh --quick   everything except the end-to-end run
#   scripts/check.sh --all-adapters   also run the check.sh of an adapter
#                              that has its own Dockerfile
#
# Run it inside the toolchain container (the devcontainer, or
# `docker run --rm -v "$PWD:/workspace" acu-toolchain scripts/check.sh`),
# where the tools match the pinned versions.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
quick=false

# In CI the checkout belongs to another user than the container's. Trust the
# workspace and the corpus checkouts for this script's git calls only, so
# acu can read the commit for its source links.
export GIT_CONFIG_COUNT=12 \
  GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0="$root" \
  GIT_CONFIG_KEY_1=safe.directory GIT_CONFIG_VALUE_1="$root/corpus/go/chi" \
  GIT_CONFIG_KEY_2=safe.directory GIT_CONFIG_VALUE_2="$root/corpus/go/cobra" \
  GIT_CONFIG_KEY_3=safe.directory GIT_CONFIG_VALUE_3="$root/corpus/typescript/immer" \
  GIT_CONFIG_KEY_4=safe.directory GIT_CONFIG_VALUE_4="$root/corpus/typescript/hono" \
  GIT_CONFIG_KEY_5=safe.directory GIT_CONFIG_VALUE_5="$root/corpus/svelte/realworld" \
  GIT_CONFIG_KEY_6=safe.directory GIT_CONFIG_VALUE_6="$root/corpus/svelte/svelte-changelog" \
  GIT_CONFIG_KEY_7=safe.directory GIT_CONFIG_VALUE_7="$root/corpus/rust/ripgrep" \
  GIT_CONFIG_KEY_8=safe.directory GIT_CONFIG_VALUE_8="$root/corpus/rust/axum" \
  GIT_CONFIG_KEY_9=safe.directory GIT_CONFIG_VALUE_9="$root/corpus/javascript/commander" \
  GIT_CONFIG_KEY_10=safe.directory GIT_CONFIG_VALUE_10="$root/corpus/python/flask" \
  GIT_CONFIG_KEY_11=safe.directory GIT_CONFIG_VALUE_11="$root/corpus/luau/rbxutil"
all_adapters=false
for arg in "$@"; do
  case "$arg" in
    --quick) quick=true ;;
    --all-adapters) all_adapters=true ;;
    *) echo "check.sh: unknown option $arg; use --quick or --all-adapters"; exit 2 ;;
  esac
done

step() { printf '\n== %s\n' "$*"; }

step "Versions: pinned tools agree"
scripts/check-pins.sh
go version
node --version
cargo --version
python3 --version

# The TypeScript adapter's checks need the workspace installed.
step "Node workspace: install, format"
npm ci --no-audit --no-fund
npm run format:check

# Each adapter keeps its own checks in adapters/<name>/check.sh, so a new
# adapter adds its checks without a change here. The order is the folders'
# sorted order. An adapter with its own Dockerfile needs tools that this
# image lacks, and .github/workflows/adapter-reusable.yml checks it in its
# own image; --all-adapters runs it here, on a machine that has its tools.
for dir in adapters/*/; do
  dir=${dir%/}
  name=$(basename "$dir")
  if [[ -f "$dir/Dockerfile" ]] && ! $all_adapters; then
    step "Adapter $name: its own workflow runs check.sh in its own image, skipped"
  elif [[ -f "$dir/check.sh" ]]; then
    step "Adapter $name: adapters/$name/check.sh"
    bash "$dir/check.sh"
  else
    step "Adapter $name: no check.sh, skipped"
  fi
done

step "Viewer: type check, tests, build"
npm run check -w viewer
npm test -w viewer
npm run build -w viewer

step "acu: format, lints, tests; release build of acu and the Rust adapter"
cargo fmt --all --check
cargo clippy -p atlas-carries-us --all-targets -- -D warnings
CI=${CI:-1} cargo test -p atlas-carries-us
cargo build --release --workspace

if $quick; then
  echo; echo "check.sh: quick checks passed"
  exit 0
fi

step "End to end: each example"
git submodule update --init --checkout --depth 1 corpus/go/chi corpus/go/cobra corpus/typescript/immer corpus/typescript/hono \
  corpus/svelte/realworld corpus/svelte/svelte-changelog corpus/rust/ripgrep corpus/rust/axum \
  corpus/javascript/commander corpus/python/flask
(cd adapters/go && go install ./cmd/acu-adapter-go)
# acu runs the TypeScript adapter from its build in this checkout, and the
# Rust adapter from beside itself in target/release.
mkdir -p out
for ex in lending chi cobra immer hono realworld svelte-changelog mixed lending-rust ripgrep axum \
  commander lending-js lending-python flask; do
  echo "-- $ex"
  ./target/release/acu extract -c "examples/$ex/atlas.yaml" -o "out/$ex.json"
  node tests/e2e/counts.mjs "out/$ex.json" "examples/$ex/counts.json"
  ./target/release/acu build -d "out/$ex.json" -o "out/site-$ex"
  node tests/e2e/smoke.mjs "out/site-$ex" "out/shot-$ex"
  node tests/e2e/smoke.mjs "out/site-$ex" "out/shot-$ex-light" --light
done

step "MCP server: every tool on chi and Cobra, and a drafted tour step in the viewer"
node tests/e2e/mcp.mjs ./target/release/acu out/mcp

step "Studio: set up a fixture in the browser, edit the tour and regions, and check the API's guards"
node tests/e2e/studio.mjs ./target/release/acu out/studio

step "This project's own map: every unit, file and item documented"
./target/release/acu extract -c atlas.yaml -o out/self.json
node tests/e2e/docs.mjs out/self.json
./target/release/acu build -d out/self.json -o out/site-self
node tests/e2e/smoke.mjs out/site-self out/shot-self
node tests/e2e/smoke.mjs out/site-self out/shot-self-light --light

echo; echo "check.sh: all checks passed"
