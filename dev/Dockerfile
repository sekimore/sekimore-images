# syntax=docker/dockerfile:1
# Development image: Debian trixie with common toolchains. No AI agents are included.
#
# Flavours (build args, any non-empty value enables):
#   CHROMIUM  browser and CJK / emoji fonts
#   TAURI     libraries needed to build and test Tauri apps on Linux
#   AWS       AWS CLI v2
#
# Every download is pinned by version and checked: sha256 for uv, mise and
# git-delta, a GPG signature for the AWS CLI, the published sum for rustup-init.
# Git clones are pinned by commit.
#
# The digest below is the multi-arch index of debian:trixie.
# Update: docker buildx imagetools inspect debian:trixie
FROM debian:trixie@sha256:db311a288aef4e4e0a3c2c1de9a948150774c7a16ac449fc117c899faff8902c

ARG CHROMIUM=
ARG TAURI=
ARG AWS=
ARG TARGETARCH

ARG MISE_VERSION=2026.10.17
ARG MISE_SHA256_arm64=cac510e51793ad45e65fe92305bdbe4309c9c60b5907badbc7eba111738ab08f
ARG MISE_SHA256_amd64=17565e268c5542d8ce944321e17af81e0b741b65af4aa7e8e010ee77376a4aa3
ARG NODE_VERSION=24.21.0
ARG UV_VERSION=0.12.23
ARG UV_SHA256_arm64=6524bd338177ed50d035d39354e12545e993bbeba2ecbddf0480c5b3a81d313f
ARG UV_SHA256_amd64=9167d72b3319674b6303c4cbe071854bba13ebdf3d76b1a7cbdc175471fb66d6
ARG PYTHON_VERSION=3.14
ARG SHELLCHECK_VERSION=0.11.0
ARG RUST_VERSION=1.89.0
ARG DELTA_VERSION=0.18.2
ARG DELTA_SHA256_amd64=1658c7b61825d411b50734f34016101309e4b6e7f5799944cf8e4ac542cebd7f
ARG DELTA_SHA256_arm64=937781aa7788e1510858743fff6c9a8b4a69fe0a22a7c8a69493e633227939a9
ARG AWSCLI_VERSION=2.44.11
# Fingerprint of the AWS CLI team key (dev/aws-cli-team.asc). The key expires 2027-07-01.
ARG AWSCLI_SIGNER_FPR=FB5DB77FD5C118B80511ADA8A6310ACC4672475C
ARG OHMYZSH_REF=632ed7fc4db05c69070e0aae261a16c0401ce89a
ARG ZSH_COMPLETIONS_REF=642da3a1c6b7b34e1b1d8a04cc485e7c0f7ef100
ARG ZSH_AUTOSUGGESTIONS_REF=85919cd1ffa7d2d5412f6d3fe437ebdbeeec4fc5
ARG FAST_SYNTAX_HIGHLIGHTING_REF=4672ad5dd9ad68a7effc1476d65afb7c584ce2b3

SHELL ["/bin/bash", "-euo", "pipefail", "-c"]

RUN pkgs="zsh git openssh-client build-essential pkg-config fzf iproute2 iputils-ping bind9-dnsutils jq nano vim pv wget curl \
 ca-certificates unzip xz-utils rsync gnupg media-types less man-db procps"; \
 [ -z "$CHROMIUM" ] || pkgs="$pkgs chromium fonts-noto-cjk fonts-noto-color-emoji"; \
 [ -z "$TAURI" ] || pkgs="$pkgs libwebkit2gtk-4.1-dev libgtk-3-dev libsoup-3.0-dev libjavascriptcoregtk-4.1-dev \
 libayatana-appindicator3-dev librsvg2-dev libxdo-dev libssl-dev"; \
 export DEBIAN_FRONTEND=noninteractive; \
 apt-get -qq update; \
 # shellcheck disable=SC2086 # package list
 apt-get -qq install -y --no-install-recommends $pkgs; \
 apt-get clean; rm -rf /var/lib/apt/lists/*

# git-delta (sha256 checked).
RUN case "$TARGETARCH" in \
   arm64) sha=$DELTA_SHA256_arm64 ;; \
   amd64) sha=$DELTA_SHA256_amd64 ;; \
   *) echo "unsupported CPU: $TARGETARCH" >&2; exit 1 ;; \
 esac; \
 curl -fsSL -o /tmp/delta.deb "https://github.com/dandavison/delta/releases/download/$DELTA_VERSION/git-delta_${DELTA_VERSION}_${TARGETARCH}.deb"; \
 echo "$sha  /tmp/delta.deb" | sha256sum -c --quiet; \
 dpkg -i /tmp/delta.deb; rm -f /tmp/delta.deb

# uv (sha256 checked), then Python through uv.
RUN case "$TARGETARCH" in \
   arm64) machine=aarch64 sha=$UV_SHA256_arm64 ;; \
   amd64) machine=x86_64 sha=$UV_SHA256_amd64 ;; \
   *) echo "unsupported CPU: $TARGETARCH" >&2; exit 1 ;; \
 esac; \
 curl -fsSL -o /tmp/uv.tar.gz "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$machine-unknown-linux-gnu.tar.gz"; \
 echo "$sha  /tmp/uv.tar.gz" | sha256sum -c --quiet; \
 tar -C /tmp -xzf /tmp/uv.tar.gz; \
 install -m 0755 "/tmp/uv-$machine-unknown-linux-gnu/uv" "/tmp/uv-$machine-unknown-linux-gnu/uvx" /usr/local/bin/; \
 rm -rf "/tmp/uv.tar.gz" "/tmp/uv-$machine-unknown-linux-gnu"; \
 export HOME=/root UV_PYTHON_INSTALL_DIR=/opt/python; \
 uv python install -q "$PYTHON_VERSION"; \
 py=$(uv python find --managed-python "$PYTHON_VERSION"); \
 ln -sfn "$py" /usr/local/bin/python; \
 ln -sfn "$py" /usr/local/bin/python3

# mise (sha256 checked), node and shellcheck. Versions live in /etc/mise/config.toml;
# a user can override them with `mise use -g`.
RUN case "$TARGETARCH" in \
   arm64) arch=arm64 sha=$MISE_SHA256_arm64 ;; \
   amd64) arch=x64 sha=$MISE_SHA256_amd64 ;; \
   *) echo "unsupported CPU: $TARGETARCH" >&2; exit 1 ;; \
 esac; \
 curl -fsSL -o /tmp/mise.tar.gz "https://mise.jdx.dev/v$MISE_VERSION/mise-v$MISE_VERSION-linux-$arch.tar.gz"; \
 echo "$sha  /tmp/mise.tar.gz" | sha256sum -c --quiet; \
 tar -C /tmp -xzf /tmp/mise.tar.gz; \
 install -m 0755 /tmp/mise/bin/mise /usr/local/bin/mise; \
 rm -rf /tmp/mise.tar.gz /tmp/mise; \
 export MISE_SYSTEM_DATA_DIR=/opt/mise HOME=/root MISE_YES=1; \
 install -d -m 0755 /opt/mise /opt/mise/installs /opt/mise/shims; \
 mise install --system "node@$NODE_VERSION" "shellcheck@$SHELLCHECK_VERSION"; \
 mise reshim --system; \
 install -d -m 0755 /etc/mise; \
 printf '[tools]\nnode = "%s"\nshellcheck = "%s"\n' "$NODE_VERSION" "$SHELLCHECK_VERSION" > /etc/mise/config.toml; \
 chmod -R a-w /opt/mise

# Rust: rustup-init with the sum the upstream publishes next to it. The sum comes
# from the same host as the binary, so it guards against a corrupt download only.
RUN case "$TARGETARCH" in \
   arm64) triple=aarch64-unknown-linux-gnu ;; \
   amd64) triple=x86_64-unknown-linux-gnu ;; \
   *) echo "unsupported CPU: $TARGETARCH" >&2; exit 1 ;; \
 esac; \
 base="https://static.rust-lang.org/rustup/dist/$triple"; \
 curl --proto '=https' --tlsv1.2 -fsSL -o /tmp/rustup-init "$base/rustup-init"; \
 sum=$(curl --proto '=https' --tlsv1.2 -fsSL "$base/rustup-init.sha256" | cut -d' ' -f1); \
 echo "$sum  /tmp/rustup-init" | sha256sum -c --quiet; \
 chmod +x /tmp/rustup-init; \
 RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo /tmp/rustup-init -q -y --no-modify-path --profile minimal \
   --default-toolchain "$RUST_VERSION" -c rustfmt -c clippy; \
 rm -f /tmp/rustup-init; \
 chmod -R a-w /opt/rustup /opt/cargo

# AWS CLI v2 (AWS=1), pinned by version. The zip's detached signature is checked
# against the AWS CLI team key embedded in this repository, whose fingerprint
# must equal AWSCLI_SIGNER_FPR.
COPY aws-cli-team.asc /tmp/aws-cli-team.asc
RUN if [ -n "$AWS" ]; then \
   case "$TARGETARCH" in arm64) machine=aarch64 ;; amd64) machine=x86_64 ;; *) echo "unsupported CPU: $TARGETARCH" >&2; exit 1 ;; esac; \
   url="https://awscli.amazonaws.com/awscli-exe-linux-$machine-$AWSCLI_VERSION.zip"; \
   curl -fsSL -o /tmp/aws.zip "$url"; \
   curl -fsSL -o /tmp/aws.zip.sig "$url.sig"; \
   export GNUPGHOME; GNUPGHOME=$(mktemp -d); \
   gpg --batch --quiet --import /tmp/aws-cli-team.asc; \
   gpg --batch --with-colons --fingerprint | grep "^fpr:::::::::$AWSCLI_SIGNER_FPR:" > /dev/null; \
   gpg --batch --status-fd 1 --verify /tmp/aws.zip.sig /tmp/aws.zip | grep "^\[GNUPG:\] VALIDSIG $AWSCLI_SIGNER_FPR " > /dev/null; \
   unzip -q /tmp/aws.zip -d /tmp; \
   /tmp/aws/install > /dev/null; \
   rm -rf /tmp/aws.zip /tmp/aws.zip.sig /tmp/aws "${GNUPGHOME:?}"; \
 fi; \
 rm -f /tmp/aws-cli-team.asc

# PATH, zsh, and the dev user (uid 1000).
RUN cat > /etc/profile.d/10-dev.sh <<'E'
umask 022
export MISE_SYSTEM_DATA_DIR=/opt/mise RUSTUP_HOME=/opt/rustup
# Caches go under /work so they survive when the container is re-created.
export CARGO_HOME=/work/.cache/cargo UV_CACHE_DIR=/work/.cache/uv npm_config_cache=/work/.cache/npm
case ":$PATH:" in
  *":/opt/mise/shims:"*) ;;
  *) PATH="$HOME/.local/bin:$HOME/.local/share/mise/shims:/opt/mise/shims:/opt/cargo/bin:$PATH" ;;
esac
export PATH
E
RUN echo '. /etc/profile.d/10-dev.sh' >> /etc/zsh/zshenv; \
 useradd -m -u 1000 -U -s /bin/zsh dev; \
 git config --system core.pager delta; \
 git config --system interactive.diffFilter 'delta --color-only'; \
 git config --system --add safe.directory /work

# Same PATH and variables for non-login exec and shell.
ENV MISE_SYSTEM_DATA_DIR=/opt/mise RUSTUP_HOME=/opt/rustup \
    CARGO_HOME=/work/.cache/cargo UV_CACHE_DIR=/work/.cache/uv npm_config_cache=/work/.cache/npm \
    PATH=/home/dev/.local/bin:/home/dev/.local/share/mise/shims:/opt/mise/shims:/opt/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

USER dev
WORKDIR /home/dev
RUN umask 022; \
 clone() { git init -q "$3"; git -C "$3" fetch -q --depth 1 "https://github.com/$1.git" "$2"; git -C "$3" checkout -q FETCH_HEAD; }; \
 clone ohmyzsh/ohmyzsh "$OHMYZSH_REF" .oh-my-zsh; \
 chmod -R go-w .oh-my-zsh; \
 p=.oh-my-zsh/custom/plugins; \
 clone zsh-users/zsh-completions "$ZSH_COMPLETIONS_REF" $p/zsh-completions; \
 clone zsh-users/zsh-autosuggestions "$ZSH_AUTOSUGGESTIONS_REF" $p/zsh-autosuggestions; \
 clone zdharma-continuum/fast-syntax-highlighting "$FAST_SYNTAX_HIGHLIGHTING_REF" $p/fast-syntax-highlighting; \
 mkdir -p .local/share/mise/installs .local/share/mise/shims .local/bin
COPY --chown=dev:dev <<'Z' /home/dev/.zshrc
export ZSH="$HOME/.oh-my-zsh"
ZSH_THEME=robbyrussell
DISABLE_AUTO_UPDATE=true
plugins=(git zsh-completions zsh-autosuggestions fast-syntax-highlighting)
source "$ZSH/oh-my-zsh.sh"
ZSH_AUTOSUGGEST_STRATEGY=(history completion)
bindkey '^I' autosuggest-accept
eval "$(mise activate zsh)"
Z
CMD ["/bin/zsh"]
