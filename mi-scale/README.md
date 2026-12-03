[![version](https://img.shields.io/github/v/release/axelcypher/hassio-miscale-revamp)](../../releases)
[![ha_badge](https://img.shields.io/badge/Home%20Assistant-Add%20On-blue.svg)](https://www.home-assistant.io/)

# Home Assistant Add-on: Xiaomi Mi Scale

[aarch64-shield]: https://img.shields.io/badge/aarch64-yes-green.svg
[amd64-shield]: https://img.shields.io/badge/amd64-yes-green.svg
![aarch64-shield]
![amd64-shield]

Reads weight measurements from Xiaomi Body Scales via Bluetooth. See [Documentation](./DOCS.md) for full setup and configuration.

## Installation
Add `https://github.com/axelcypher/hassio-miscale-revamp` as an add-on repository in Home Assistant and install the **Xiaomi Mi Scale** add-on from there.

## Image build & publish
`.github/workflows/ci.yml` calls the shared HA add-on workflow from [ci-workflows](https://github.com/axelcypher/ci-workflows) (`ha-addon.yml`). It builds a multi-arch image and publishes it to:

`ghcr.io/axelcypher/hassio-miscale-revamp`

| Event | What happens |
| --- | --- |
| Pull request against `dev` or `main` | addon-linter, hadolint, checks (Python, shell scripts) and a test build for amd64 and aarch64, nothing is published |
| Push to `dev` | checks and multi-arch build, image `:dev` and `:sha-<short>` |
| Push to `main` | checks only |
| Tag `vX.Y.Z` on `main` | release: image `:X.Y.Z`, `:vX.Y.Z` and `:latest` (amd64, aarch64), then `version: "X.Y.Z"` in `mi-scale/config.yaml` on `main` and `dev`, GitHub release with the `CHANGELOG.md` entry |

Home Assistant pulls the image tag named in `version`, so the workflow sets the version only after the image is pushed.

Releasing: feature PRs go to `dev`, `main` only gets PRs from `dev`. Add a `## [X.Y.Z]` entry to `CHANGELOG.md` on `dev`, merge `dev` into `main`, then tag `vX.Y.Z` on `main`.

## Credit
Original add-on author: [@lolouk44](https://github.com/lolouk44).
