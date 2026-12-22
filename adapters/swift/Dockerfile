# The Swift adapter's toolchain image: the Swift toolchain that builds and
# tests the adapter and compiles the packages it maps, stable Rust that
# builds acu, Node that compares the count snapshots, and git that fetches
# the corpus project. CI builds it with the repository's root as its
# context and runs adapters/swift/check.sh in it
# (.github/workflows/adapter-swift.yml). adapters/swift/pins lists the
# versions that other files repeat; scripts/check-pins.sh checks them.
#
#   docker build -f adapters/swift/Dockerfile -t acu-adapter-swift .
#   docker run --rm -v "$PWD:/workspace" acu-adapter-swift bash adapters/swift/check.sh
#
# Behind a TLS-inspecting proxy, pass its CA certificate as the secret
# extra_ca (AGENTS.md, "Working in a restricted network").

# The registry that serves the official images; mirror.gcr.io serves the
# same digests when Docker Hub refuses anonymous pulls.
ARG REGISTRY=docker.io
ARG SWIFT_IMAGE=${REGISTRY}/library/swift:6.4.1-bookworm@sha256:e677be0af505f8888d2151774b24b996a82728b853a0eab477d82e9df49e5e55
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3

FROM ${NODE_IMAGE} AS node
FROM ${RUST_IMAGE} AS rust

# The Swift image carries the toolchain, its libIndexStore, clang and git.
# Rust and Node join it from their own images, so each keeps its pinned
# version.
FROM ${SWIFT_IMAGE}

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:${PATH} \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=node /usr/local/bin/node /usr/local/bin/node

# An optional extra CA certificate for the system, then git and a C
# compiler driver for cargo's linker, with apt over HTTPS.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && sed -i 's#http://deb.debian.org#https://deb.debian.org#g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates gcc git libc6-dev \
 && rm -rf /var/lib/apt/lists/* \
 && swift --version \
 && cargo --version \
 && node --version \
 && mkdir -p /workspace

WORKDIR /workspace
