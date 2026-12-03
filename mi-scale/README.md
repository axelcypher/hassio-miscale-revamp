[![version](https://img.shields.io/github/v/release/axelcypher/hassio-miscale-revamp)](../../releases)
[![ha_badge](https://img.shields.io/badge/Home%20Assistant-Add%20On-blue.svg)](https://www.home-assistant.io/)

# Home Assistant Add-on: Xiaomi Mi Scale

[aarch64-shield]: https://img.shields.io/badge/aarch64-yes-green.svg
[amd64-shield]: https://img.shields.io/badge/amd64-yes-green.svg
[armv6-shield]: https://img.shields.io/badge/armv6-yes-green.svg
[armv7-shield]: https://img.shields.io/badge/armv7-yes-green.svg
[i386-shield]: https://img.shields.io/badge/i386-yes-green.svg
![aarch64-shield]
![amd64-shield]
![armv6-shield]
![armv7-shield]
![i386-shield]

Reads weight measurements from Xiaomi Body Scales via Bluetooth. See [Documentation](./DOCS.md) for full setup and configuration.

## Installation
Add `https://github.com/axelcypher/hassio-miscale-revamp` as an add-on repository in Home Assistant and install the **Xiaomi Mi Scale** add-on from there.

## Image build & publish
The workflow `.github/workflows/container-image.yml` builds a multi-arch image and publishes it to:

`ghcr.io/axelcypher/hassio-miscale-revamp`

| Event | What happens |
| --- | --- |
| Pull request against `dev` or `main` | checks (JSON, Python, shell scripts) and an amd64 test build, nothing is published |
| Push to `dev` | checks and multi-arch build, image `:dev` and `:sha-<short>` |
| Push to `main` | checks only |
| Tag `vX.Y.Z` on `main` | release: image `:X.Y.Z`, `:vX.Y.Z` and `:latest`, GitHub release |

The tag must match `version` in `mi-scale/config.json`, because Home Assistant pulls the image tag named there.

Releasing: feature PRs go to `dev`, `main` only gets PRs from `dev`. Bump `version` in `mi-scale/config.json` and add a `CHANGELOG.md` entry on `dev`, merge `dev` into `main`, then tag `vX.Y.Z` on `main`.

## Credit
Original add-on author: [@lolouk44](https://github.com/lolouk44).
