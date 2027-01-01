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
- git-delta is checked against a pinned sha256.
- The AWS CLI zip is checked with its GPG signature against the AWS CLI team key embedded in the repository (fingerprint in the Dockerfile; the key expires 2027-07-01).
- oh-my-zsh and its three plugins are pinned by commit.

## vm-images

The gw and zone VM images of [sekimore-vm](https://github.com/sekimore/sekimore-vm), as OCI artifacts in
`ghcr.io/sekimore/vm-images`. sekimore-vm pins them by digest and fetches them itself (`sekimore-vm fetch`).

| Tag | What |
|---|---|
| `X.Y.Z-arm64` | for Apple silicon: `gw/disk.raw.zst`, `gw/boot/{vmlinuz,initrd.img,boot.json}`, `zone/disk.raw.zst`, `licences.tsv` |
| `X.Y.Z-amd64` | the same for Windows x64 |
| `X.Y.Z-<arch>-source` | the corresponding source of every package in it (`sources.tar`: Debian source packages, sekimore-vm and sekimore-gw), and `licences.tsv` |

```
oras pull ghcr.io/sekimore/vm-images@sha256:<digest>
```

- Built by `vm-release.yml` on GitHub's runners with QEMU, by sekimore-vm's `image/build/` at the commit in `vm/pin.json`.
- Inputs pinned in `vm/pin.json`: the sekimore-vm commit, Debian's genericcloud image of a dated folder (sha512 from its `SHA512SUMS`; Debian signs none for its cloud images, so a person compares them in the pull request), Go (sha256), Rust (version), the snapshot.debian.org time every Debian package comes from.
- Each release has `vm-images.json`, the pin sekimore-vm takes, and the licence lists.
- The disks carry no SSH host keys, machine ID or other per-computer secret: each computer makes its own at the first boot.
- The images keep deb.debian.org in their apt sources, for updates after the build.

## Release

```
git tag dev-v0.1.0 && git push origin dev-v0.1.0
```

Workflows run only on a `dev-v*` tag. A manual run must start from such a tag and refuses to overwrite a published version.

VM images:

1. Actions → vm-pin → Run workflow (inputs left empty take the newest). It pushes `sekimore/vm-pin-<run>`; open a pull request from it with the text in the run's summary, compare the checksums, merge.
2. Actions → vm-release → Run workflow on `main`: a dry run.
3. The tag. Its publish job waits for a person's approval (environment `vm-release`):

   ```
   git tag vm-v0.1.0 && git push origin vm-v0.1.0
   ```

A manual run of `vm-release.yml` from anything but a `vm-v*` tag is a dry run: it builds both architectures and keeps the files as run artifacts for a day. `vm/push.py` puts every blob before any tag, and refuses a tag that holds another manifest (a version is published once); a publish job that failed while tagging can run again.

## Licence

Apache-2.0. Software inside the images keeps its own licences.
