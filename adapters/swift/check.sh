#!/usr/bin/env bash
# Runs the Swift adapter's own checks: swift-format checks the adapter's
# format, SwiftPM builds it with every warning as an error and runs its
# tests (golden file, schema validation, named facts). Then acu maps the
# fixture and swift-argument-parser, and each map must match its count
# snapshot. It needs the Swift toolchain, cargo, node and git of
# adapters/swift/Dockerfile; CI runs it in that image. Run it alone from
# any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

swift format lint --strict --configuration adapters/swift/.swift-format -r \
  adapters/swift/Package.swift adapters/swift/Sources adapters/swift/Tests
swift build --package-path adapters/swift -Xswiftc -warnings-as-errors
swift test --package-path adapters/swift
swift build -c release --package-path adapters/swift

cargo build --release -p atlas-carries-us
git submodule update --init --checkout --depth 1 corpus/swift/swift-argument-parser

mkdir -p out
for example in lending-swift swift-argument-parser; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
