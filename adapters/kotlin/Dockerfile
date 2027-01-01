# The Kotlin adapter's toolchain image: the JDK and Maven that build and test
# the adapter. CI builds it with the repository's root as its context and
# runs adapters/kotlin/check.sh in it (.github/workflows/adapter-kotlin.yml).
# The images and digests are those of adapters/java/Dockerfile;
# adapters/kotlin/pins lists the versions that other files repeat, and
# scripts/check-pins.sh checks them.
#
#   docker build -f adapters/kotlin/Dockerfile -t acu-adapter-kotlin .
#   docker run --rm -v "$PWD:/workspace" acu-adapter-kotlin bash adapters/kotlin/check.sh
#
# Behind a TLS-inspecting proxy, pass its CA certificate as the secret
# extra_ca (AGENTS.md, "Working in a restricted network").

# The registry that serves the official images; mirror.gcr.io serves the
# same digests when Docker Hub refuses anonymous pulls.
ARG REGISTRY=docker.io
ARG JDK_IMAGE=${REGISTRY}/library/eclipse-temurin:25.0.5_8-jdk@sha256:884a2f8692cc1e2c7e21f95914adf0ae0eafee9a7eb663a12169cc44468256ec
ARG MAVEN_IMAGE=${REGISTRY}/library/maven:3.9.16-eclipse-temurin-25@sha256:93b8a14ea2f412782e4e842651273b4d903e35cc496284f178fbbe2d67d00976

FROM ${MAVEN_IMAGE} AS maven

FROM ${JDK_IMAGE}

ENV MAVEN_HOME=/usr/share/maven \
    PATH=/usr/share/maven/bin:${PATH}

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY --from=maven /usr/share/maven /usr/share/maven

# An optional extra CA certificate, for the system and for the JDK.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -s /run/secrets/extra_ca ]; then \
      cp /run/secrets/extra_ca /usr/local/share/ca-certificates/extra-ca.crt && update-ca-certificates \
      && keytool -importcert -noprompt -cacerts -storepass changeit -alias extra-ca -file /run/secrets/extra_ca; \
    fi \
 && java -version \
 && mvn -version \
 && mkdir -p /workspace

WORKDIR /workspace
