#!/usr/bin/env bash
# Runs the Go adapter's own checks: gofmt, go vet, and the tests (golden
# file, schema validation, named facts). scripts/check.sh runs it; run it
# alone from any folder.
set -euo pipefail
cd "$(dirname "$0")"

unformatted=$(gofmt -l .)
if [[ -n "$unformatted" ]]; then echo "gofmt would change: $unformatted"; exit 1; fi
go vet ./...
go test ./...
