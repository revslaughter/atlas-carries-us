#!/usr/bin/env bash
# Runs the PHP adapter's own checks: Composer installs the adapter's one
# library from composer.lock, php -l parses every file of the adapter, and
# the tests (golden file, schema validation, named facts) pass with every
# warning as an error. Then acu maps the fixture and Laravel.io, and each
# map must match its count snapshot. It needs the PHP, Composer, cargo,
# node and git of adapters/php/Dockerfile; CI runs it in that image. Run it
# alone from any folder.
set -euo pipefail
cd "$(dirname "$0")/../.."

composer install --working-dir=adapters/php --no-interaction --no-progress --quiet
composer validate --working-dir=adapters/php --no-check-publish --no-check-all --strict --quiet
find adapters/php/bin adapters/php/src adapters/php/tests -type f \( -name '*.php' -o -name 'acu-adapter-php' \) -print0 \
  | sort -z | xargs -0 -n 1 php -l -d display_errors=stderr >/dev/null
php adapters/php/tests/run.php

cargo build --release -p atlas-carries-us
git submodule update --init --checkout --depth 1 corpus/php/laravel.io

mkdir -p out
for example in lending-php laravelio; do
  ./target/release/acu extract -c "examples/$example/atlas.yaml" -o "out/$example.json"
  node tests/e2e/counts.mjs "out/$example.json" "examples/$example/counts.json"
done
