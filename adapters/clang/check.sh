#!/usr/bin/env bash
# Runs the Clang adapter's own checks: every file compiles, and the tests
# (golden file, schema validation, named facts) pass with warnings as
# errors. Then acu maps the fixture and fmt, and each map must match its
# count snapshot. It needs the python3, libclang, cargo, node and git of
# adapters/clang/Dockerfile; CI runs it in that image. Run it alone from any
# folder. UPDATE_GOLDEN=1 rewrites the golden file; read the diff after.
set -euo pipefail
cd "$(dirname "$0")/../.."

python3 -m compileall -q adapters/clang/acu_adapter_clang adapters/clang/tests
python3 -W error -m unittest discover -s adapters/clang/tests

cargo build --release -p atlas-carries-us
git submodule update --init --checkout --depth 1 corpus/cpp/fmt

mkdir -p out
for example in lending-cpp fmt; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
