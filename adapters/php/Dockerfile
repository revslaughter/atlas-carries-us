# The PHP adapter's toolchain image: PHP and Composer, which install and
# test the adapter, stable Rust that builds acu, Node that compares the
# count snapshots, and git that fetches the corpus project. CI builds it with
# the repository's root as its context and runs adapters/php/check.sh in it
# (.github/workflows/adapter-php.yml). adapters/php/pins lists the versions
# that other files repeat; scripts/check-pins.sh checks them.
#
#   docker build -f adapters/php/Dockerfile -t acu-adapter-php .
#   docker run --rm -v "$PWD:/workspace" acu-adapter-php bash adapters/php/check.sh
#
# Behind a TLS-inspecting proxy, pass its CA certificate as the secret
# extra_ca (AGENTS.md, "Working in a restricted network").

# The registry that serves the official images; mirror.gcr.io serves the
# same digests when Docker Hub refuses anonymous pulls.
ARG REGISTRY=docker.io
ARG PHP_IMAGE=${REGISTRY}/library/php:8.6.0-cli-bookworm@sha256:2f60422782f43c2c09507de56c8e9085aebcde8c8316b32332520383802115c4
ARG COMPOSER_IMAGE=${REGISTRY}/library/composer:2.11.2@sha256:cd3a90dc5624c59a2f9ddf80dad08569f06416db31de519024f249d63bca554b
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3

FROM ${COMPOSER_IMAGE} AS composer
FROM ${NODE_IMAGE} AS node
FROM ${RUST_IMAGE} AS rust

FROM ${PHP_IMAGE}

ENV RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo \
    PATH=/usr/local/cargo/bin:${PATH} \
    COMPOSER_ALLOW_SUPERUSER=1 \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY --from=composer /usr/bin/composer /usr/local/bin/composer
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo /usr/local/cargo

# An optional extra CA certificate, then git, unzip for Composer, and the C
# linker that cargo needs, with apt over HTTPS.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates; \
    fi \
 && sed -i 's#http://deb.debian.org#https://deb.debian.org#g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends git unzip gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/* \
 && php --version \
 && composer --version \
 && cargo --version \
 && node --version \
 && mkdir -p /workspace

WORKDIR /workspace
