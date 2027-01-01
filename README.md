# sekimore-images

Container images, published to `ghcr.io/sekimore/…`.

## dev

Debian trixie development image. `linux/amd64` and `linux/arm64`.

- User `dev` (uid 1000), zsh with oh-my-zsh, git-delta
- Python (uv), Node, shellcheck (mise), Rust with rustfmt and clippy
- git, build-essential, jq, fzf, vim, curl, and similar
- Work directory convention: `/work` (caches live in `/work/.cache`)

Tags:

| Tag | Adds |
|---|---|
| `X.Y.Z` | base |
| `X.Y.Z-chromium` | Chromium, CJK and emoji fonts |
| `X.Y.Z-tauri` | Tauri build libraries |
| `X.Y.Z-aws` | AWS CLI v2 |

`latest`, `latest-chromium`, … follow the newest non-prerelease.

### AI agents are not included

No AI coding agent is installed. Install the one you use yourself, under its own licence.

### Pin by digest

```
docker pull ghcr.io/sekimore/dev:0.1.0
docker buildx imagetools inspect ghcr.io/sekimore/dev:0.1.0
```

```
FROM ghcr.io/sekimore/dev@sha256:<digest>
```

Each release lists the digests. Images carry SBOM and provenance attestations.

### Build locally

```
docker buildx build dev
docker buildx build --build-arg CHROMIUM=1 dev
```

### Supply chain

- The base image is pinned by digest.
- uv and mise downloads are checked against pinned sha256 sums.
- rustup-init is checked against the sum published beside it.
- git-delta and the AWS CLI are fetched by version over TLS; their upstreams publish no sums usable here.

## Release

```
git tag dev-v0.1.0 && git push origin dev-v0.1.0
```

Workflows run only on a `dev-v*` tag or by hand. Action SHAs marked `PLACEHOLDER` in `.github/workflows/release.yml` must be filled in first; the build fails while any remain.

## Licence

Apache-2.0. Software inside the images keeps its own licences.
