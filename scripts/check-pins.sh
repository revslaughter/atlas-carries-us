#!/usr/bin/env bash
# Checks that every pinned tool version agrees across the files that pin it.
# The Dockerfile holds the versions that CI and the devcontainer use; the
# other files keep builds outside the container on the same versions.
#
#   Go          Dockerfile GO_IMAGE tag      = toolchain line in adapters/go/go.mod
#   Node        Dockerfile NODE_IMAGE tag    = .node-version
#   Rust        Dockerfile RUST_IMAGE tag    = channel in rust-toolchain.toml
#   Playwright  Dockerfile PLAYWRIGHT_VERSION = tests/e2e/package.json = package-lock.json
#   TypeScript  viewer/package.json = adapters/typescript/package.json = package-lock.json
#   Svelte      adapters/typescript/package.json = package-lock.json (svelte, svelte2tsx)
#   Python      Dockerfile PYTHON_IMAGE tag  = .python-version
#   Nightly     Dockerfile RUST_NIGHTLY      = NIGHTLY in adapters/rust/src/toolchain.rs
#   rustdoc-types  adapters/rust/Cargo.toml (exact) = Cargo.lock
#   zig         Dockerfile ZIG_VERSION       = ziglang==<version> in CONTRIBUTING.md
#   cargo-zigbuild  Dockerfile CARGO_ZIGBUILD_VERSION = cargo-zigbuild@<version> in CONTRIBUTING.md
#   Actions     each `uses: <action>@<version>` agrees across .github/workflows/*.yml,
#               action.yml, examples/github-pages/*.yml and docs/github-action.md
#   This action `uses: revslaughter/atlas-carries-us@v<version>` = v + [workspace.package]
#               version in Cargo.toml, so the docs name the release that comes next
#   Adapters    each group in an adapters/<name>/pins file (format below).
#               The Dockerfile's MAVEN_IMAGE and DOTNET_IMAGE equal those of
#               adapters/java/Dockerfile and adapters/csharp/Dockerfile
#
# It also checks that each base image carries a digest, in the Dockerfile and
# in each adapters/<name>/Dockerfile, that each zig archive carries a SHA-256
# sum, and that TypeScript stays on major version 6, whose API the adapters
# and the Svelte tools use.
#
# An adapters/<name>/pins file holds one group per line:
#
#   <group> <file> <pattern> <file> <pattern> [<file> <pattern> ...]
#
# <group> names the tool. Each <file> sits relative to the repository root.
# Each <pattern> is an extended regular expression (sed -E) that matches a
# whole line of its file, from ^ to $, and captures the version in its first
# group; the first line that matches gives the value. No part holds a space:
# write [[:space:]] in a pattern. A line that starts with # holds a comment.
# docs/adapters.md ("Ship an adapter") shows an example.
set -euo pipefail
cd "$(dirname "$0")/.."

fail=0
agree() { # name, then pairs of "where" "value"
  local name=$1; shift
  local first=$2 ok=1 out=""
  while (($#)); do
    out+="    $1: ${2:-<missing>}"$'\n'
    [[ "$2" == "$first" && -n "$2" ]] || ok=0
    shift 2
  done
  if ((ok)); then echo "pins: $name $first"; else echo "pins: $name versions disagree:"; printf '%s' "$out"; fail=1; fi
}

image_arg() { grep -E "^ARG $1=" Dockerfile | head -1 | sed -E 's/^ARG [A-Z_]+=//'; }

go_image=$(image_arg GO_IMAGE)
node_image=$(image_arg NODE_IMAGE)
rust_image=$(image_arg RUST_IMAGE)
python_image=$(image_arg PYTHON_IMAGE)

while read -r img; do
  if [[ "$img" != *@sha256:* ]]; then echo "pins: the base image $img has no digest"; fail=1; fi
done < <(sed -nE 's/^ARG [A-Z0-9_]+_IMAGE=(.+)$/\1/p' Dockerfile)

tag_version() { sed -E 's/^.*:([0-9]+\.[0-9]+\.[0-9]+).*$/\1/' <<<"$1"; }

agree Go \
  "Dockerfile GO_IMAGE" "$(tag_version "$go_image")" \
  "adapters/go/go.mod toolchain" "$(sed -nE 's/^toolchain go([0-9.]+)$/\1/p' adapters/go/go.mod)"

agree Node \
  "Dockerfile NODE_IMAGE" "$(tag_version "$node_image")" \
  ".node-version" "$(tr -d ' \n' < .node-version)"

agree Rust \
  "Dockerfile RUST_IMAGE" "$(tag_version "$rust_image")" \
  "rust-toolchain.toml" "$(sed -nE 's/^channel *= *"([^"]+)".*$/\1/p' rust-toolchain.toml)"

agree Python \
  "Dockerfile PYTHON_IMAGE" "$(tag_version "$python_image")" \
  ".python-version" "$(tr -d ' \n' < .python-version)"

agree Playwright \
  "Dockerfile PLAYWRIGHT_VERSION" "$(sed -nE 's/^ARG PLAYWRIGHT_VERSION=(.+)$/\1/p' Dockerfile)" \
  "tests/e2e/package.json" "$(sed -nE 's/^ *"playwright": *"([^"]+)".*$/\1/p' tests/e2e/package.json)" \
  "package-lock.json" "$(node -e 'const l=require("./package-lock.json");process.stdout.write(l.packages["node_modules/playwright"]?.version??"")' 2>/dev/null || true)"

npm_pin() { sed -nE "s/^ *\"$1\": *\"([^\"]+)\".*$/\1/p" "$2" | head -1; }

agree TypeScript \
  "viewer/package.json" "$(npm_pin typescript viewer/package.json)" \
  "adapters/typescript/package.json" "$(npm_pin typescript adapters/typescript/package.json)" \
  "package-lock.json" "$(node -e 'const l=require("./package-lock.json");process.stdout.write(l.packages["node_modules/typescript"]?.version??"")' 2>/dev/null || true)"

ts_version=$(npm_pin typescript adapters/typescript/package.json)
if [[ "$ts_version" != 6.* ]]; then
  echo "pins: TypeScript $ts_version leaves major version 6; the adapters need the TypeScript 6 API (see docs/adapters/typescript.md)."
  fail=1
fi

lock_pin() { node -e 'const l=require("./package-lock.json");process.stdout.write(l.packages["node_modules/"+process.argv[1]]?.version??"")' "$1" 2>/dev/null || true; }

for pkg in svelte svelte2tsx; do
  agree "$pkg" \
    "adapters/typescript/package.json" "$(npm_pin "$pkg" adapters/typescript/package.json)" \
    "package-lock.json" "$(lock_pin "$pkg")"
done

agree "Rust nightly" \
  "Dockerfile RUST_NIGHTLY" "$(sed -nE 's/^ARG RUST_NIGHTLY=(.+)$/\1/p' Dockerfile)" \
  "adapters/rust/src/toolchain.rs NIGHTLY" "$(sed -nE 's/^pub const NIGHTLY: &str = "([^"]+)";$/\1/p' adapters/rust/src/toolchain.rs)"

agree rustdoc-types \
  "adapters/rust/Cargo.toml" "$(sed -nE 's/^rustdoc-types = "=([^"]+)"$/\1/p' adapters/rust/Cargo.toml)" \
  "Cargo.lock" "$(awk '/^name = "rustdoc-types"$/{getline; gsub(/version = |"/, ""); print}' Cargo.lock)"

agree zig \
  "Dockerfile ZIG_VERSION" "$(sed -nE 's/^ARG ZIG_VERSION=(.+)$/\1/p' Dockerfile)" \
  "CONTRIBUTING.md" "$(sed -nE 's/^.*ziglang==([0-9][0-9.]*).*$/\1/p' CONTRIBUTING.md | head -1)"

for arch in AMD64 ARM64; do
  if ! grep -qE "^ARG ZIG_SHA256_${arch}=[0-9a-f]{64}$" Dockerfile; then
    echo "pins: the Dockerfile gives no SHA-256 sum in ZIG_SHA256_${arch}"
    fail=1
  fi
done

agree cargo-zigbuild \
  "Dockerfile CARGO_ZIGBUILD_VERSION" "$(sed -nE 's/^ARG CARGO_ZIGBUILD_VERSION=(.+)$/\1/p' Dockerfile)" \
  "CONTRIBUTING.md" "$(sed -nE 's/^.*cargo-zigbuild@([0-9][0-9.]*).*$/\1/p' CONTRIBUTING.md | head -1)"

# Each GitHub action runs at one version in every workflow, in the action
# that users run (action.yml), in the example workflow for that action, and
# in its docs. Each line of `uses` holds <action>@<version>; awk compares
# the whole name, so one action's name never matches inside another's.
action_files=()
for f in .github/workflows/*.yml action.yml examples/github-pages/*.yml docs/github-action.md; do
  [[ -f "$f" ]] && action_files+=("$f")
done
uses_pattern='uses: *[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[^[:space:]`]+'
uses=$(grep -hoE "$uses_pattern" "${action_files[@]}" | sed -E 's/^uses: *//' | LC_ALL=C sort -u)
while read -r action; do
  versions=$(awk -F@ -v a="$action" '$1 == a {print $2}' <<<"$uses")
  if [[ "$versions" == *$'\n'* ]]; then
    echo "pins: $action versions disagree:"
    grep -nE "uses: *$action@" "${action_files[@]}" | sed 's/^/    /'
    fail=1
  else
    echo "pins: $action $versions"
  fi
done < <(awk -F@ '{print $1}' <<<"$uses" | LC_ALL=C sort -u)

# This repository's own action: the docs and the example name the release
# that Cargo.toml names. Raise both together before each release.
own=$(awk -F@ '$1 == "revslaughter/atlas-carries-us" {print $2}' <<<"$uses" | head -1)
if [[ -n "$own" ]]; then
  agree "this action's tag" \
    "uses: revslaughter/atlas-carries-us@ (action.yml, examples, docs)" "$own" \
    "Cargo.toml [workspace.package] version" "v$(sed -nE '/^\[workspace\.package\]$/,/^\[/s/^version = "([^"]+)"$/\1/p' Cargo.toml)"
fi

# Each adapter's own groups, from adapters/<name>/pins (format at the top).
# The \x01 byte separates sed's parts, so a pattern may hold a slash.
sep=$'\x01'
pin_value() { # file, pattern: the first group of the first line that matches
  sed -nE "s${sep}$2${sep}\\1${sep}p" "$1" | head -1
}
for pins in adapters/*/pins; do
  [[ -f "$pins" ]] || continue
  n=0
  while IFS= read -r line || [[ -n "$line" ]]; do
    n=$((n + 1))
    [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
    read -ra part <<<"$line"
    if ((${#part[@]} < 5 || ${#part[@]} % 2 == 0)); then
      echo "pins: $pins line $n needs a group name and two or more pairs of file and pattern"
      fail=1
      continue
    fi
    sources=()
    for ((i = 1; i < ${#part[@]}; i += 2)); do
      file=${part[i]} pattern=${part[i + 1]} value=""
      if [[ ! -f "$file" ]]; then
        file="$file (no such file)"
      elif ! value=$(pin_value "$file" "$pattern" 2>&1); then
        echo "pins: $pins line $n: sed refuses the pattern $pattern: $value"
        value=""
      fi
      sources+=("$file" "$value")
    done
    agree "${part[0]} ($pins)" "${sources[@]}"
  done <"$pins"
done

# Each adapter's own toolchain image names its base images in ARG lines
# that end in _IMAGE, as the Dockerfile does; each needs a digest.
for dockerfile in adapters/*/Dockerfile; do
  [[ -f "$dockerfile" ]] || continue
  while read -r img; do
    if [[ "$img" != *@sha256:* ]]; then echo "pins: $dockerfile names the base image $img without a digest"; fail=1; fi
  done < <(sed -nE 's/^ARG [A-Z0-9_]+_IMAGE=(.+)$/\1/p' "$dockerfile")
done

if ((fail)); then
  echo "pins: change every file in a group together (see CONTRIBUTING.md, \"Versions\")."
  exit 1
fi
