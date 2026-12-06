#!/usr/bin/env bash
# Runs the TypeScript adapter's own checks: the type check, the tests
# (golden file, schema validation, named facts, doc and glob units), and the
# build, which acu runs inside this repository. It needs the Node workspace
# installed (`npm ci` at the root), as scripts/check.sh does before it runs
# this script. Prettier runs for the whole workspace in scripts/check.sh.
set -euo pipefail
cd "$(dirname "$0")/../.."

npm run check -w adapters/typescript
npm test -w adapters/typescript
npm run build -w adapters/typescript
