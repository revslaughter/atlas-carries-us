#!/usr/bin/env bash
# Runs scripts/check.sh in the pinned toolchain image (acu-toolchain), from the
# main checkout or from a git worktree. It passes on the proxy variables and,
# behind a TLS-inspecting proxy, the CA bundle.
#
#   scripts/check-docker.sh --quick             the quick checks
#   scripts/check-docker.sh                     every check
#   ACU_CA=/path/ca.pem scripts/check-docker.sh --quick
#
# ACU_CA names a full CA bundle. Without it, the script takes SSL_CERT_FILE,
# then /root/.ccr/ca-bundle.crt, when a proxy variable holds a value.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD

if ! docker info >/dev/null 2>&1; then
  echo "check-docker.sh: the docker daemon does not answer; start it, then run this again" >&2
  exit 1
fi

# The tree mounts at its own path, because the .git file of a worktree names
# the main repository by an absolute path.
common=$(cd "$(git rev-parse --git-common-dir)" && pwd)
args=(--rm -v "$root:$root" -w "$root")
[[ $common == "$root/.git" ]] || args+=(-v "$common:$common")

proxy=${HTTPS_PROXY:-${https_proxy:-}}
if [[ -n $proxy ]]; then
  for name in HTTP_PROXY HTTPS_PROXY NO_PROXY http_proxy https_proxy no_proxy; do
    args+=(-e "$name")
  done
  # A proxy on the host's loopback answers only on the host's network.
  if [[ $proxy =~ (127\.0\.0\.1|localhost) ]]; then
    args+=(--network host)
  fi
fi

ca=${ACU_CA:-}
if [[ -z $ca && -n $proxy ]]; then
  ca=${SSL_CERT_FILE:-/root/.ccr/ca-bundle.crt}
  [[ -f $ca ]] || ca=
fi
if [[ -n $ca ]]; then
  if [[ ! -f $ca ]]; then
    echo "check-docker.sh: no CA bundle at $ca; correct ACU_CA" >&2
    exit 1
  fi
  args+=(-v "$ca:/etc/acu-ca.pem:ro")
  for name in SSL_CERT_FILE NODE_EXTRA_CA_CERTS npm_config_cafile CARGO_HTTP_CAINFO GIT_SSL_CAINFO; do
    args+=(-e "$name=/etc/acu-ca.pem")
  done
fi

exec docker run "${args[@]}" acu-toolchain scripts/check.sh "$@"
