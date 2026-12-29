# Atlas Carries Us: one pinned definition of the tools that build, test and
# run it.
#
# Stages:
#   toolchain  Go, Node, Rust (stable, and the pinned nightly that the Rust
#              adapter runs) and Playwright's Chromium. The VS Code
#              devcontainer and CI use it; scripts/check.sh runs every check
#              inside it. It runs on the build machine's own platform.
#   cross      The toolchain, plus zig and cargo-zigbuild, which link Rust
#              programs for another operating system or architecture.
#   build      Builds the viewer, acu and the Go, TypeScript, Rust, Luau,
#              Python and C++ adapters into /out, for the platform that
#              --platform names (TARGETOS and TARGETARCH). It runs on the
#              build machine's own platform and cross-compiles, so no step
#              runs under emulation.
#   build-java, build-csharp  Build the Java and the C# adapter into /out,
#              each in its language's own image. Their output runs on every
#              platform. The runtime image leaves both out.
#   export     The contents of /out of the three build stages, for
#              `--output`: it writes the programs to a folder on the host.
#              scripts/docker-export.sh runs it. Its --platform option picks
#              linux/amd64, linux/arm64, darwin/amd64, darwin/arm64,
#              windows/amd64 or windows/arm64.
#   rust-nightly  The pinned nightly alone, for the runtime image.
#   runtime    acu and the Go, TypeScript, Rust, Python and Luau adapters,
#              plus the Go toolchain that the Go adapter needs to load
#              packages, the Node runtime that runs the TypeScript adapter,
#              the nightly Rust toolchain whose rustdoc and rust-analyzer the
#              Rust adapter runs, and the CPython that runs the Python
#              adapter. The Luau adapter needs no tool. The image holds no
#              JDK, .NET SDK or Clang, so the Java, C# and C++ adapters stay
#              out. The default target. It builds for linux platforms only.
#
#   docker build --target toolchain -t acu-toolchain .
#   docker run --rm -v "$PWD:/workspace" acu-toolchain scripts/check.sh
#
#   docker build -t acu .
#   docker run --rm -v "$PWD:/work" -p 4321:4321 acu serve --addr 0.0.0.0:4321
#
#   scripts/docker-export.sh [--platform darwin/arm64] [<folder>]
#   docker build --platform darwin/arm64 --target export --provenance=false \
#     --output type=local,dest=out/docker .
#
# Each base image names its version in the tag and its exact content in the
# digest. To move to a new version, change both; the image's page on Docker
# Hub lists the digest of each tag.
#
# REGISTRY selects a mirror of Docker Hub, for example mirror.gcr.io, when
# Docker Hub limits anonymous pulls. The digests stay the same.
#
# Builds behind a TLS-inspecting proxy: pass the proxy's CA certificate as a
# build secret, and the proxy itself as build arguments:
#   docker build --secret id=extra_ca,src=/path/to/ca.pem \
#     --build-arg HTTPS_PROXY --build-arg https_proxy .

ARG REGISTRY=docker.io
ARG GO_IMAGE=${REGISTRY}/library/golang:1.26.11-bookworm@sha256:dc40a13b61304647ed7e5d581d246b86413dfc29d63c6d018310feb93cd98fc0
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3
# The nightly whose rustdoc writes the JSON format that the Rust adapter
# reads. Keep it in step with NIGHTLY in adapters/rust/src/toolchain.rs.
ARG RUST_NIGHTLY=nightly-2026-11-01
# CPython for the Python adapter, which needs only the standard library.
# Keep the tag in step with .python-version.
ARG PYTHON_IMAGE=${REGISTRY}/library/python:3.13.17-slim-bookworm@sha256:e32be0e55814a08977501ca863271d9bd02443710db8f2afaf8372e2c4508530
# Maven with its JDK, and the .NET SDK, which build the Java and the C#
# adapter. Keep each line in step with the adapter's own Dockerfile
# (adapters/java/pins and adapters/csharp/pins; scripts/check-pins.sh checks
# them). The .NET image comes from Microsoft's own registry.
ARG MAVEN_IMAGE=${REGISTRY}/library/maven:3.9.16-eclipse-temurin-25@sha256:93b8a14ea2f412782e4e842651273b4d903e35cc496284f178fbbe2d67d00976
ARG DOTNET_IMAGE=mcr.microsoft.com/dotnet/sdk:10.0.404-noble@sha256:cf3f65c82e25016f002204a1940137934f5a368b4fa7084b6b744b08a4832eff

# The Go, Node and CPython of the build machine, for the toolchain stage.
FROM --platform=$BUILDPLATFORM ${GO_IMAGE} AS go
FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS node
FROM --platform=$BUILDPLATFORM ${PYTHON_IMAGE} AS python
# The Node and CPython of the target platform, for the runtime image.
FROM ${NODE_IMAGE} AS node-target
FROM ${PYTHON_IMAGE} AS python-target

# ---------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM ${RUST_IMAGE} AS toolchain

# Keep in step with "playwright" in tests/e2e/package.json.
ARG PLAYWRIGHT_VERSION=1.63.0
ARG RUST_NIGHTLY

ENV GOTOOLCHAIN=local \
    GOPATH=/go \
    PATH=/usr/local/go/bin:/go/bin:${PATH} \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# An optional extra CA certificate, then git, with apt over HTTPS.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && sed -i 's#http://deb.debian.org#https://deb.debian.org#g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY --from=go /usr/local/go /usr/local/go
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
COPY --from=python /usr/local/bin/python3.13 /usr/local/bin/python3.13
COPY --from=python /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=python /usr/local/lib/libpython3.13.so.1.0 /usr/local/lib/

RUN ln -s python3.13 /usr/local/bin/python3 \
 && ldconfig \
 && ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && rustup component add rustfmt clippy \
 && rustup toolchain install "${RUST_NIGHTLY}" --profile minimal --component rust-src,rust-analyzer \
 && npx --yes "playwright@${PLAYWRIGHT_VERSION}" install --with-deps chromium \
 && rm -rf /root/.npm /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 --shell /bin/bash dev \
 && mkdir -p /go /workspace \
 && chown -R dev:dev /go /usr/local/cargo /usr/local/rustup /workspace

WORKDIR /workspace

# ---------------------------------------------------------------------------
# zig links the Rust programs for every target platform: it carries the C
# libraries and linkers of Linux (glibc), macOS and Windows (MinGW).
# cargo-zigbuild runs cargo with zig as the linker. The zig archive comes from
# the ziglang package on PyPI, a wheel that holds the official zig release;
# its SHA-256 sum checks it. Keep ZIG_VERSION and CARGO_ZIGBUILD_VERSION in
# step with CONTRIBUTING.md (scripts/check-pins.sh checks them).
FROM toolchain AS cross

ARG ZIG_VERSION=0.16.0
ARG ZIG_SHA256_AMD64=9fcda73f62b851dd72a54b710ad40a209896db14cfb13649e62191243556342b
ARG ZIG_SHA256_ARM64=e27d409812b11e0fb89ed0200cf2e55b6464d43f9461553104e4a4f9a94a1fd5
ARG CARGO_ZIGBUILD_VERSION=0.24.1
ARG BUILDARCH

ENV PATH=/opt/zig/ziglang:${PATH}

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl unzip \
 && rm -rf /var/lib/apt/lists/* \
 && case "${BUILDARCH}" in \
      amd64) wheel="manylinux_2_12_x86_64.manylinux2010_x86_64.musllinux_1_1_x86_64"; sum="${ZIG_SHA256_AMD64}" ;; \
      arm64) wheel="manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64"; sum="${ZIG_SHA256_ARM64}" ;; \
      *) echo "Dockerfile: zig has no pinned archive for a ${BUILDARCH} build machine; build on amd64 or arm64." >&2; exit 1 ;; \
    esac \
 && curl -fsSLo /tmp/zig.whl "https://files.pythonhosted.org/packages/py3/z/ziglang/ziglang-${ZIG_VERSION}-py3-none-${wheel}.whl" \
 && echo "${sum}  /tmp/zig.whl" | sha256sum -c - \
 && unzip -q /tmp/zig.whl 'ziglang/*' -d /opt/zig \
 && rm /tmp/zig.whl \
 && zig version \
 && cargo install --locked "cargo-zigbuild@${CARGO_ZIGBUILD_VERSION}" \
 && rm -rf /usr/local/cargo/registry

# ---------------------------------------------------------------------------
FROM cross AS build

WORKDIR /src
COPY package.json package-lock.json ./
COPY viewer/package.json viewer/
COPY adapters/typescript/package.json adapters/typescript/
COPY tests/e2e/package.json tests/e2e/
RUN npm ci --no-audit --no-fund
# The TypeScript adapter's run-time dependencies alone, from the same lock
# file: the TypeScript compiler, svelte and svelte2tsx. They hold JavaScript
# only, so one copy serves every platform.
RUN mkdir /deps \
 && cp -r package.json package-lock.json viewer adapters tests /deps/ \
 && (cd /deps && npm ci --omit=dev --no-audit --no-fund -w adapters/typescript) \
 && rm -rf /deps/node_modules/@atlas-carries-us /deps/node_modules/.bin /root/.npm
COPY adapters/go/go.mod adapters/go/go.sum adapters/go/
RUN cd adapters/go && go mod download
COPY . .
# The viewer and the TypeScript adapter: the same on every platform. The
# TypeScript adapter needs its compiled source and its run-time dependencies
# from /deps, and nothing else at run time. It reads JavaScript too, so
# JavaScript needs no toolchain of its own.
RUN npm run build -w viewer \
 && npm run build -w adapters/typescript \
 && mkdir -p /out/acu-adapter-typescript/dist \
 && cp adapters/typescript/package.json /out/acu-adapter-typescript/ \
 && cp -r adapters/typescript/dist/src /out/acu-adapter-typescript/dist/src \
 && cp -r /deps/node_modules /out/acu-adapter-typescript/node_modules \
 && chmod +x /out/acu-adapter-typescript/dist/src/main.js
# acu, acu-adapter-rust, acu-adapter-luau and acu-adapter-go for the target
# platform, with .exe on Windows. The suffix .2.28 on the Linux triples makes the Linux
# programs need glibc 2.28 or later. MACOSX_DEPLOYMENT_TARGET names macOS 12,
# the oldest macOS that this Go version supports.
ARG TARGETOS
ARG TARGETARCH
RUN case "${TARGETOS}/${TARGETARCH}" in \
      linux/amd64) triple=x86_64-unknown-linux-gnu; suffix=.2.28 ;; \
      linux/arm64) triple=aarch64-unknown-linux-gnu; suffix=.2.28 ;; \
      darwin/amd64) triple=x86_64-apple-darwin; suffix= ;; \
      darwin/arm64) triple=aarch64-apple-darwin; suffix= ;; \
      windows/amd64) triple=x86_64-pc-windows-gnu; suffix= ;; \
      windows/arm64) triple=aarch64-pc-windows-gnullvm; suffix= ;; \
      *) echo "Dockerfile: acu builds for linux, darwin and windows on amd64 and arm64, not ${TARGETOS}/${TARGETARCH}; choose one of those with --platform." >&2; exit 1 ;; \
    esac \
 && ext= \
 && if [ "${TARGETOS}" = windows ]; then ext=.exe; fi \
 && rustup target add "${triple}" \
 && MACOSX_DEPLOYMENT_TARGET=12.0 cargo zigbuild --release --locked --target "${triple}${suffix}" \
      -p atlas-carries-us -p acu-adapter-rust -p acu-adapter-luau \
 && cp "target/${triple}/release/acu${ext}" "target/${triple}/release/acu-adapter-rust${ext}" \
      "target/${triple}/release/acu-adapter-luau${ext}" /out/ \
 && (cd adapters/go && CGO_ENABLED=0 GOOS="${TARGETOS}" GOARCH="${TARGETARCH}" \
      go build -trimpath -o "/out/acu-adapter-go${ext}" ./cmd/acu-adapter-go)
# The Python adapter as one zip application (the standard zipapp module): the
# package's source, without bytecode, and a top-level __main__.py that runs
# the package as `python3 -m acu_adapter_python` does, exit status included.
# Any python3 of version 3.12 or later runs it. On Linux and macOS the file
# starts with a #! line and takes the name acu-adapter-python, so acu runs it
# from beside itself. Windows reads no #! line, so there the file takes the
# name acu-adapter-python.pyz, which acu runs with Python.
RUN name=acu-adapter-python \
 && if [ "${TARGETOS}" = windows ]; then name=acu-adapter-python.pyz; fi \
 && mkdir /tmp/pyapp \
 && cp -r adapters/python/acu_adapter_python /tmp/pyapp/ \
 && find /tmp/pyapp -name __pycache__ -prune -exec rm -rf {} + \
 && printf 'import runpy\nrunpy.run_module("acu_adapter_python", run_name="__main__", alter_sys=True)\n' > /tmp/pyapp/__main__.py \
 && python3 -m zipapp /tmp/pyapp -p '/usr/bin/env python3' -o "/out/${name}" \
 && chmod 755 "/out/${name}" \
 && rm -rf /tmp/pyapp
# The C++ adapter as a folder that acu runs with Python, the same on every
# platform. It takes no zip application, because libclang reads the headers
# in its folder stubs/ from the disk.
RUN mkdir /out/acu-adapter-clang \
 && cp -r adapters/clang/__main__.py adapters/clang/acu_adapter_clang /out/acu-adapter-clang/ \
 && find /out/acu-adapter-clang -name __pycache__ -prune -exec rm -rf {} +

# ---------------------------------------------------------------------------
# The Java adapter: one jar that holds no other library and runs on every
# platform. acu runs it with `java -jar`. Maven reads no proxy variable, so
# the step hands it the proxy of the build arguments as Java properties.
FROM --platform=$BUILDPLATFORM ${MAVEN_IMAGE} AS build-java
WORKDIR /src
COPY adapters/java/pom.xml ./
COPY adapters/java/src/main src/main
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      keytool -importcert -noprompt -cacerts -storepass changeit -alias extra-ca -file /run/secrets/extra_ca; \
    fi \
 && proxy="${HTTPS_PROXY:-${https_proxy:-}}" \
 && if [ -n "${proxy}" ]; then \
      proxy="${proxy#*://}"; proxy="${proxy%%/*}"; \
      set -- -Daether.connector.http.useSystemProperties=true "-Dhttps.proxyHost=${proxy%:*}" "-Dhttps.proxyPort=${proxy##*:}"; \
    fi \
 && mvn -B -q "$@" -Dmaven.test.skip=true package \
 && mkdir /out \
 && cp target/acu-adapter-java.jar /out/

# ---------------------------------------------------------------------------
# The C# adapter: its folder of .NET assemblies, which run on every platform.
# acu runs acu-adapter-csharp.dll with `dotnet`, so the folder needs no
# program for one system (UseAppHost). Roslyn's translated messages stay out.
FROM --platform=$BUILDPLATFORM ${DOTNET_IMAGE} AS build-csharp
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1
WORKDIR /src
COPY adapters/csharp/global.json adapters/csharp/nuget.config ./
COPY adapters/csharp/src src
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && rm -rf src/obj \
 && dotnet restore src/AcuAdapterCsharp.csproj --locked-mode \
 && dotnet publish src/AcuAdapterCsharp.csproj -c Release --no-restore -o /out/acu-adapter-csharp \
      -p:UseAppHost=false -p:SatelliteResourceLanguages=en -p:DebugType=none -p:PublishDocumentationFile=false

# ---------------------------------------------------------------------------
# The build output alone, with no base image. Use it with --output to write
# acu and its eight adapters to a folder on the host, for the platform that
# --platform names: acu, acu-adapter-go, acu-adapter-luau,
# acu-adapter-python, acu-adapter-rust, acu-adapter-java.jar, and the folders
# acu-adapter-clang/, acu-adapter-csharp/ and acu-adapter-typescript/. On
# Windows the four compiled programs end in .exe, and the Python adapter in
# .pyz. Linux programs need glibc 2.28 or later; macOS programs need macOS 12
# or later. Keep runtime the last stage, so that a build without --target
# still makes the runtime image.
FROM scratch AS export
COPY --from=build /out /
COPY --from=build-java /out /
COPY --from=build-csharp /out /

# ---------------------------------------------------------------------------
# The pinned nightly alone, for the target platform: the runtime image copies
# this stage's rustup and cargo folders, which then hold no stable toolchain.
FROM ${RUST_IMAGE} AS rust-nightly
ARG RUST_NIGHTLY
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && rustup toolchain install "${RUST_NIGHTLY}" --profile minimal --component rust-src,rust-analyzer \
 && rustup default "${RUST_NIGHTLY}" \
 && for t in $(rustup toolchain list | awk '{print $1}' | grep -v "^${RUST_NIGHTLY}"); do rustup toolchain uninstall "$t"; done \
 && rm -rf /usr/local/rustup/downloads /usr/local/rustup/tmp /usr/local/cargo/registry

# ---------------------------------------------------------------------------
FROM ${GO_IMAGE} AS runtime

LABEL org.opencontainers.image.title="Atlas Carries Us" \
      org.opencontainers.image.description="acu and its Go, TypeScript, Rust, Python and Luau adapters: turn a code base and its doc comments into an interactive map." \
      org.opencontainers.image.source="https://github.com/revslaughter/atlas-carries-us" \
      org.opencontainers.image.licenses="MIT"

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:${PATH}
COPY --from=rust-nightly /usr/local/rustup /usr/local/rustup
COPY --from=rust-nightly /usr/local/cargo /usr/local/cargo
COPY --from=build /out/acu /out/acu-adapter-go /out/acu-adapter-luau /out/acu-adapter-rust /usr/local/bin/
COPY --from=node-target /usr/local/bin/node /usr/local/bin/node
COPY --from=build /out/acu-adapter-typescript /usr/local/lib/acu-adapter-typescript
RUN ln -s /usr/local/lib/acu-adapter-typescript/dist/src/main.js /usr/local/bin/acu-adapter-typescript
# The Python adapter: CPython, and the same zip application that the
# release archives ship, so a test of the image tests that form.
COPY --from=python-target /usr/local/bin/python3.13 /usr/local/bin/python3.13
COPY --from=python-target /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=python-target /usr/local/lib/libpython3.13.so.1.0 /usr/local/lib/
COPY --from=build /out/acu-adapter-python /usr/local/bin/acu-adapter-python
RUN ln -s python3.13 /usr/local/bin/python3 \
 && ldconfig
# The image exists to read a repository that you mount into it, which
# belongs to your user, not the container's. Let git read it, so acu can name
# the commit in source links.
RUN git config --system --add safe.directory '*'
WORKDIR /work
EXPOSE 4321
ENTRYPOINT ["acu"]
CMD ["--help"]
