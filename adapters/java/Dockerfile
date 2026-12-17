# The Java adapter's toolchain image: the JDK and Maven that build and test
# the adapter, stable Rust that builds acu, Node that compares the count
# snapshots, and git that fetches the corpus project. CI builds it with the
# repository's root as its context and runs adapters/java/check.sh in it
# (.github/workflows/adapter-java.yml). adapters/java/pins lists the
# versions that other files repeat; scripts/check-pins.sh checks them.
#
#   docker build -f adapters/java/Dockerfile -t acu-adapter-java .
#   docker run --rm -v "$PWD:/workspace" acu-adapter-java bash adapters/java/check.sh
#
# Behind a TLS-inspecting proxy, pass its CA certificate as the secret
# extra_ca (AGENTS.md, "Working in a restricted network").

# The registry that serves the official images; mirror.gcr.io serves the
# same digests when Docker Hub refuses anonymous pulls.
ARG REGISTRY=docker.io
ARG JDK_IMAGE=${REGISTRY}/library/eclipse-temurin:25.0.5_8-jdk@sha256:884a2f8692cc1e2c7e21f95914adf0ae0eafee9a7eb663a12169cc44468256ec
ARG MAVEN_IMAGE=${REGISTRY}/library/maven:3.9.16-eclipse-temurin-25@sha256:93b8a14ea2f412782e4e842651273b4d903e35cc496284f178fbbe2d67d00976
ARG NODE_IMAGE=${REGISTRY}/library/node:26.13.1-bookworm-slim@sha256:5df79989ed685e09f0a98019db4cebfb22fb9df1a53c0161664a011f7ff6b0f1
ARG RUST_IMAGE=${REGISTRY}/library/rust:1.97.1-slim-bookworm@sha256:2775a09d208ff0d7c1f50490c45b62db929e87ba1dcbc3f2132ac71a704bcdd3

FROM ${JDK_IMAGE} AS jdk
FROM ${MAVEN_IMAGE} AS maven
FROM ${NODE_IMAGE} AS node

FROM ${RUST_IMAGE}

ENV JAVA_HOME=/opt/java/openjdk \
    MAVEN_HOME=/usr/share/maven \
    PATH=/opt/java/openjdk/bin:/usr/share/maven/bin:${PATH} \
    NODE_USE_SYSTEM_CA=1

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY --from=jdk /opt/java/openjdk /opt/java/openjdk
COPY --from=maven /usr/share/maven /usr/share/maven
COPY --from=node /usr/local/bin/node /usr/local/bin/node

# An optional extra CA certificate, for the system and for the JDK, then git
# with apt over HTTPS.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates \
      && keytool -importcert -noprompt -cacerts -storepass changeit -alias extra-ca -file /run/secrets/extra_ca; \
    fi \
 && sed -i 's#http://deb.debian.org#https://deb.debian.org#g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && java -version \
 && mvn -version \
 && node --version \
 && mkdir -p /workspace

WORKDIR /workspace
