# The Clang adapter's toolchain image: CPython that runs the adapter,
# libclang and Clang's own headers from LLVM, the C++ standard library's
# headers that C++ code includes, stable Rust that builds acu, Node that
# compares the count snapshots, and git that fetches the corpus project. CI
# builds it with the repository's root as its context and runs
# adapters/clang/check.sh in it (.github/workflows/adapter-clang.yml):
#
#   docker build -f adapters/clang/Dockerfile -t acu-adapter-clang .
#   docker run --rm -v "$PWD:/workspace" acu-adapter-clang bash adapters/clang/check.sh
#
# Each base image names its version in the tag and its exact content in the
# digest. libclang comes from apt.llvm.org, LLVM's own package archive, at
# one exact package version. LLVM makes no long-term releases, and the
# archive keeps only the newest build of each release branch. So the image
# pins the last build of the newest branch that LLVM has finished: that
# build stays in the archive. adapters/clang/pins lists the versions that
# other files repeat; scripts/check-pins.sh checks them.
#
# REGISTRY selects a mirror of Docker Hub, as in the main Dockerfile. Behind
# a TLS-inspecting proxy, pass its CA certificate as the secret extra_ca
# (AGENTS.md, "Working in a restricted network").
ARG REGISTRY=docker.io
ARG PYTHON_IMAGE=${REGISTRY}/library/python:3.13.17-slim-bookworm@sha256:e32be0e55814a08977501ca863271d9bd02443710db8f2afaf8372e2c4508530
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1

FROM ${RUST_IMAGE} AS rust
FROM ${NODE_IMAGE} AS node

FROM ${PYTHON_IMAGE}

# The LLVM release, the exact package version on apt.llvm.org, and the
# SHA-256 sum of the key that signs that archive.
ARG LLVM_VERSION=22.1.8
ARG LLVM_PACKAGE=1:22.1.8~++20260714014842+ca7933e47d3a-1~exp1~20260714134950.86
ARG LLVM_SIGNER_SHA256=8b2a587ffd672c4687e7581dad4b2f6c1bb2ad6b480cd9771ba2ff48e0b8c75d

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:${PATH} \
    PYTHONDONTWRITEBYTECODE=1 \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# An optional extra CA certificate; then git, the C compiler that links acu,
# the C++ library's headers, and libclang, with apt over HTTPS. The first
# check refuses a package version that belongs to another LLVM release.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && [[ "${LLVM_PACKAGE}" == "1:${LLVM_VERSION}~"* ]] \
 && major="${LLVM_VERSION%%.*}" \
 && sed -i 's#http://deb.debian.org#https://deb.debian.org#g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gcc git libc6-dev libstdc++-12-dev \
 && curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key -o /etc/apt/keyrings/llvm.asc \
 && echo "${LLVM_SIGNER_SHA256}  /etc/apt/keyrings/llvm.asc" | sha256sum -c - \
 && echo "deb [signed-by=/etc/apt/keyrings/llvm.asc] https://apt.llvm.org/bookworm/ llvm-toolchain-bookworm-${major} main" > /etc/apt/sources.list.d/llvm.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      "libclang1-${major}=${LLVM_PACKAGE}" "libllvm${major}=${LLVM_PACKAGE}" "libclang-common-${major}-dev=${LLVM_PACKAGE}" \
 && rm -rf /var/lib/apt/lists/*

COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=node /usr/local/bin/node /usr/local/bin/node

# rust-toolchain.toml asks for rustfmt and clippy; add them now, so that
# cargo fetches nothing more when check.sh builds acu.
RUN rustup component add rustfmt clippy \
 && python3 --version \
 && node --version

WORKDIR /workspace
