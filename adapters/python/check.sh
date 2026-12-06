#!/usr/bin/env bash
# Runs the Python adapter's own checks: every file compiles, and the tests
# (golden file, schema validation, named facts) pass with warnings as
# errors. scripts/check.sh runs it; run it alone from any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

python3 -m compileall -q adapters/python/acu_adapter_python adapters/python/tests
python3 -W error -m unittest discover -s adapters/python/tests
