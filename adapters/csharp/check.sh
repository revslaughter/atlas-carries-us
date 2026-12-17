#!/usr/bin/env bash
# Runs the C# adapter's own checks: dotnet format finds no change to make,
# the adapter and its tests build with every warning as an error, and the
# tests pass (golden file, schema validation, named facts). Then acu maps
# the fixture and TodoApi, and each map must match its count snapshot. It
# needs the .NET SDK, cargo, node and git of adapters/csharp/Dockerfile; CI
# runs it in that image. Run it alone from any folder. UPDATE_GOLDEN=1
# rewrites the golden file; read the diff after.
set -euo pipefail
cd "$(dirname "$0")/../.."

export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
tests=adapters/csharp/tests/AcuAdapterCsharp.Tests.csproj

dotnet restore "$tests" --locked-mode
dotnet format "$tests" --no-restore --verify-no-changes
dotnet build "$tests" -c Release --no-restore
dotnet adapters/csharp/tests/bin/Release/net10.0/acu-adapter-csharp-tests.dll

cargo build --release -p atlas-carries-us
git submodule update --init --checkout --depth 1 corpus/csharp/TodoApi

mkdir -p out
for example in lending-csharp todoapi; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
