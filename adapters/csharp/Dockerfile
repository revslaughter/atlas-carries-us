# The C# adapter's toolchain image: the .NET SDK that builds and runs the
# adapter, the stable Rust that builds acu, and Node for the count snapshot.
# .github/workflows/adapter-csharp.yml builds it with the repository's root
# as its context and runs adapters/csharp/check.sh in it:
#
#   docker build -f adapters/csharp/Dockerfile -t acu-adapter-csharp .
#   docker run --rm -v "$PWD:/workspace" -w /workspace acu-adapter-csharp \
#     bash adapters/csharp/check.sh
#
# Each base image names its version in the tag and its exact content in the
# digest. adapters/csharp/pins keeps DOTNET_IMAGE in step with global.json,
# and RUST_IMAGE and NODE_IMAGE in step with the repository's Dockerfile.
# REGISTRY selects a mirror of Docker Hub, as in that Dockerfile; the .NET
# image comes from Microsoft's own registry.
#
# Builds behind a TLS-inspecting proxy: pass the proxy's CA certificate as a
# build secret, as the repository's Dockerfile describes.
ARG REGISTRY=docker.io
ARG DOTNET_IMAGE=mcr.microsoft.com/dotnet/sdk:10.0.404-noble@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1

FROM ${RUST_IMAGE} AS rust
FROM ${NODE_IMAGE} AS node

FROM ${DOTNET_IMAGE}

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:${PATH} \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1 \
    DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 \
    NUGET_PACKAGES=/opt/nuget \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# An optional extra CA certificate, then the C compiler that links acu. The
# .NET image holds git already.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*

COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo /usr/local/cargo
COPY --from=node /usr/local/bin/node /usr/local/bin/node

# rust-toolchain.toml asks for rustfmt and clippy; add them now, so that
# cargo fetches nothing when check.sh builds acu.
RUN rustup component add rustfmt clippy

# Restore the adapter's packages into the image, from the lock files, so
# that check.sh needs no network for them.
WORKDIR /restore
COPY adapters/csharp/global.json adapters/csharp/nuget.config ./
COPY adapters/csharp/src/AcuAdapterCsharp.csproj adapters/csharp/src/packages.lock.json src/
COPY adapters/csharp/tests/AcuAdapterCsharp.Tests.csproj adapters/csharp/tests/packages.lock.json tests/
RUN dotnet restore tests/AcuAdapterCsharp.Tests.csproj --locked-mode \
 && rm -rf /restore

WORKDIR /workspace
