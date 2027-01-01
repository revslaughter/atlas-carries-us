#!/usr/bin/env bash
# Runs the Kotlin adapter's own checks: Maven compiles the adapter with every
# compiler warning as an error, runs its tests (one golden file for each
# fixture folder, and schema validation), packs the jar and runs the tests of
# the program itself. It needs the JDK and Maven of adapters/kotlin/Dockerfile;
# CI runs it in that image. Run it alone from any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

mvn -B -q -f adapters/kotlin/pom.xml verify
