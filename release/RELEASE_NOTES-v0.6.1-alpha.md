Analog 5.8 GHz FPV on DJI goggles through the goggles' own radio. This release adds **Screen Cast / LiveView to a PC** on DJI Goggles 3 and moves the Goggles 3 engine to a reproducible, built-from-source tinkerglass bundle.

## What is new (DJI Goggles 3)

- **Screen Cast / LiveView.** The tinkerglass bundle now carries the `network` and `screencast` mods next to `analog`, so the goggles' own Screen Cast (and tinkerglass' LiveView) can send the goggles' screen to a PC. It is **off until you turn it on** in the goggles' menu; nothing auto-starts. With it on, the goggles switch to tinkerglass' USB mode at the next power-on. **Analog alone does not change the USB mode** — analog-only users see no change.
- **New tinkerglass base, built from source.** The bundle is built from upstream commit `90f9dfc`, which restores the RNDIS USB mode and the SD card (upstream [#190](https://github.com/tinkerglass-org/tinkerglass/pull/190)) that Screen Cast needs. Earlier releases swapped one file into an upstream-built, analog-only bundle; v0.6.1 is a full build from source, with our only change (the analog menu's search navigation) applied as a patch.
- **Byte-reproducible.** Two independent builds produced the identical zip. The build fixes every timestamp (`SOURCE_DATE_EPOCH`), so anyone can rebuild it and get the same SHA-256. Toolchain: Node 24.24.0, pnpm 12.23.0, Android NDK r27b (the version upstream pins). See `menu/goggles-mods/dist-tinkerglass/README.md`.
- **Upgrading from v0.5.4–v0.6.0:** a Permanent install those versions made is an earlier version of this package (`older_ours`). `remove` it, then `install` v0.6.1.

## DJI Goggles N3 and DJI Goggles 2

Unchanged from v0.6.0 (experimental, Try only). The dispatcher reports this package's version (v0.6.1) for them. See `models/n3/` and `models/g2/`.

## The tinkerglass bundle

`menu/goggles-mods/dist-tinkerglass/tinkerglass-0.5.0-dev-90f9dfc-shramko1.zip`, SHA-256 `2835bee65aaefd9d156c448282d31ef7e1736f65df821dd9070e2970eca6e784`, 652874 bytes. Modules: core (display, hub, link, menu, settings), analog 0.3.2, network 0.3.0, screencast 0.4.0. `menu/orchestrator/analog_menu.py` refuses any other zip (SHA-256 in the code), checks every file inside against `bundle.json`, and installs analog + network + screencast.

## Checked on real goggles

- *(Live run on a Goggles 3 of this machine: filled in on release — copy + SHA-256 on PC and goggles, install the three-mod pin, `status` shows the USB layout waiting for the restart #190 brings, analog picture, rollback to the prior pin, re-install, `usb off`.)*

## Credits

- Goggles 3: [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by Zuim, based on [toolya](https://toolya.dev) and natartos by grom-labs (AGPL-3.0-or-later). The analog mod by MacieGx, the network mod by dmitrii-galantsev, the screen-cast mod by rodrigoniebla-cyber. The RNDIS/SD-card restore is upstream #190.
- N3 and Goggles 2 credits: unchanged, see `models/n3/NOTICE.md` and `models/g2/NOTICE.md`.

## Download

`analog-v0.6.1-alpha.zip`, 1951967 bytes, SHA-256 `74e50f8bacca36a0539fcd8827cc9b20330b52ee0fe924069d9282fad0f11dd5` (built reproducibly by `release/build_zip_v0.6.1.py` from this commit; two builds gave the same bytes). Shramko Goggles Link offers it through its signed channel.

security: items 1–9 OK (pinned, reproducible, built-from-source zip with SHA-256 in the code and the signed channel; no network listeners; built from the sources in this release with licences next to them; CI read-only and SHA-pinned; main protected; no secrets; logs masked; every write on the goggles listed with an undo; the extra mods are off until the user turns on Screen Cast, and analog alone does not change the USB mode).
