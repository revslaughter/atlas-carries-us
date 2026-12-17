#!/usr/bin/env bash
# Runs the Java adapter's own checks: Maven compiles the adapter with every
# javac lint as an error and runs its tests (golden file, schema validation,
# named facts). Then acu maps the fixture and Spring PetClinic, and each map
# must match its count snapshot. It needs the JDK, Maven, cargo, node and
# git of adapters/java/Dockerfile; CI runs it in that image. Run it alone
# from any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

mvn -B -q -f adapters/java/pom.xml verify

cargo build --release -p atlas-carries-us
git submodule update --init --checkout --depth 1 corpus/java/spring-petclinic

mkdir -p out
for example in lending-java spring-petclinic; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
