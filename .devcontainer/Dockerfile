# Canonical development environment for this repository.
#
# Tool versions are deliberately not declared here. `.tool-versions` and
# `requirements-dev.txt` are authoritative (see CONTRIBUTING.md), and this
# image installs exactly what they declare, so the container is a consumer of
# those declarations rather than a second source of truth.
#
# mise is the one exception: it is the installer that reads the declarations,
# and it is absent from its own tool registry, so it cannot be declared as a
# managed tool. It is pinned here by version and checksum instead.

FROM mcr.microsoft.com/devcontainers/base:trixie@sha256:41ff7ce12ec45f2704f27a6e091831186ad922ec8112e6339425bfefdf5a70f9

ARG MISE_VERSION=2026.12.7
ARG MISE_SHA256_AMD64=a2d323c21b4e5386fe556aef130f2268620ad0a2fc4c7aff664e4275868a749f
ARG MISE_SHA256_ARM64=98442d0a565fbd25a8e1393e9a830c8f118215210713065668109bada9e507a4

USER root

RUN set -eux; \
    architecture="$(dpkg --print-architecture)"; \
    case "${architecture}" in \
      amd64) mise_architecture=x64; mise_sha256="${MISE_SHA256_AMD64}" ;; \
      arm64) mise_architecture=arm64; mise_sha256="${MISE_SHA256_ARM64}" ;; \
      *) echo "Unsupported architecture: ${architecture}" >&2; exit 1 ;; \
    esac; \
    curl --fail --location --silent --show-error \
      "https://github.com/jdx/mise/releases/download/v${MISE_VERSION}/mise-v${MISE_VERSION}-linux-${mise_architecture}.tar.gz" \
      --output /tmp/mise.tar.gz; \
    echo "${mise_sha256}  /tmp/mise.tar.gz" | sha256sum --check; \
    tar --extract --gzip --file /tmp/mise.tar.gz --directory /tmp; \
    install -m 0755 /tmp/mise/bin/mise /usr/local/bin/mise; \
    rm -rf /tmp/mise /tmp/mise.tar.gz; \
    mise --version

# The toolchain lives under /opt rather than in the user's home directory, so
# that it is owned by the image rather than by whichever account opens it.
ENV MISE_DATA_DIR=/opt/mise
ENV MISE_TRUSTED_CONFIG_PATHS=/workspaces
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:/opt/mise/shims:${PATH}

RUN install --directory --owner vscode --group vscode /opt/mise /opt/venv /opt/toolchain

# A login shell, which is what an editor terminal usually starts, sources
# /etc/profile and replaces PATH with the system default, dropping everything
# set above. Re-adding the toolchain here keeps it available in both shell
# kinds rather than only in the non-login ones.
RUN printf 'export PATH="%s:${PATH}"\n' /opt/venv/bin:/opt/mise/shims \
      > /etc/profile.d/10-toolchain-path.sh

USER vscode

# The declarations are copied on their own so that editing unrelated files does
# not invalidate the layer that installs the toolchain.
COPY --chown=vscode:vscode .tool-versions requirements-dev.lock /opt/toolchain/

RUN set -eux; \
    cd /opt/toolchain; \
    mise trust --yes; \
    mise install --yes; \
    mise exec -- python -m venv "${VIRTUAL_ENV}"; \
    "${VIRTUAL_ENV}"/bin/python -m pip install --no-cache-dir --disable-pip-version-check \
      --require-hashes --requirement requirements-dev.lock; \
    mise reshim
