# Shramko Analog FPV Link v0.6.0 - DJI Goggles N3 module (experimental Try)

Analog 5.8 GHz FPV in the **DJI Goggles N3** (`ro.build.product` = `e3t_zv300`), on firmware **01.00.0900**,
received by the goggles' own Sparrow2 radio - no external receiver. This module is the N3 half of the v0.6.0
package; the Goggles 3 package is in `release/v0.5.4/` and the maintainer's dispatcher
(`release/v0.6.0/analog_cli.py`) routes each goggles model to its module by `ro.build.product`.

> **NOT verified on N3 hardware.** There is no DJI Goggles N3 on the maintainer's bench. The on-goggles binaries
> are built from the sources in [`source/`](source/) and are **not** committed to the repository. The whole N3
> path is experimental and is verified by N3 owners - please help in
> [issue #73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73).

## What it does

- **Try only, 100% volatile (RAM).** Everything is deployed under `/data/local/tmp/odji/`. It never writes
  `/vendor` or `/system`. **Switching the goggles off and on always restores 100% stock DJI O4** - that is the
  rollback. There is **no Permanent mode for the N3 in v0.6.0**: `install`, `remove`, `boot-off/on`, `usb-off/on`,
  `pause` and `resume` refuse with a plain line.
- The volatile launcher mirrors the AnalG3N standalone path: it loads the Sparrow2 AP (RX-only) hook, starts a
  standalone PAL/NTSC FM-CVBS daemon, and reloads `dji_glasses` with an overlay so **Switch Aircraft -> Analog FPV**
  appears natively. Latency on this first step is whatever the stock pipeline gives; cutting it is later work.

## Entry onto the goggles: a root adb you already have

The N3's adb is **not** root by default, and **v0.6.0 ships no new exploit** and carries none. It uses a root adb
that is already open on firmware 01.00.0900 - for example the one the owner opens with Shramko Goggles Link's
experimental N3 path, or their own method. When adb does not see a **rooted** N3 on **01.00.0900**, every verb
refuses and writes nothing (`status` answers "needs root ADB on 01.00.0900").

## The CLI (menu-cli/1)

`analog_cli_n3.py` speaks the same protocol and prints the same JSON object as the Goggles 3 entry
(`docs/goggles-link-contract.md`), plus an extra `n3` field (`{model, ready, reason, firmware_want, ...}`) that a
reader may use and an older program ignores.

```
python -X utf8 -I analog_cli_n3.py status [--json]              read-only: what is on the N3, and if it is ready
python -X utf8 -I analog_cli_n3.py try   --accept-risk [--json] Temporary (RAM): ANALOG until power-off
python -X utf8 -I analog_cli_n3.py end   --accept-risk [--json] stop the Temporary now, revert the radio to stock
```

Options match the Goggles 3 entry: `--adb`, `--out`, `--lock`, `--serial`, `--expect-device`,
`--expect-incremental`, `--label`, `--no-service-mode` (accepted for parity; the N3 module never launches an
installer, so with no device it answers `needs_service_mode` either way), `--ggl-setup` (accepted, ignored on the
N3). Every verb but `status` needs `--accept-risk`.

`n3.reason` values: `ok`, `no_device`, `more_than_one_device`, `not_n3`, `wrong_firmware`, `needs_root_adb`,
`payload_not_built`, `verb_not_in_n3_v0_6_0`. When the built payload is absent (as in this source-only release),
`status` reports `payload_not_built` and `try` refuses with it and writes nothing.

## Building the payload from source

```
bash source/build.sh          # writes bin/ and bin/mods/ ; see source/build.sh for the toolchains
```

The radio hooks need the GNU Arm bare-metal toolchain (`arm-none-eabi-gcc`): clang/zig code is larger and
overflows the Cortex-M7 ITCM hole, so they cannot build the hooks. The Linux-side daemon/control/probe and the
bionic mod `.so` set build with an aarch64 compiler (NDK clang is the reference). `build.sh` asserts each M7
hook's entry symbol and size cap and stops rather than ship a hook that does not fit.

## Sources and licences

`source/` holds the C we build, ported from:
- **TamairNV/analog-n3** - GPL-3.0-or-later - the N3 port of AnalG3N (the live analog daemon, CVBS decoder, AP hook,
  UI mods, volatile launcher). Base.
- **LAP87/OpenDJI** - MIT - Sparrow2 SDR groundwork (the N3 shares the Sparrow2 radio with the Goggles 3).

See [`NOTICE.md`](NOTICE.md). The module is distributed under GPL-3.0-or-later (compatible with the repository's
AGPL-3.0 for conveying). We do **not** ship any third-party prebuilt binary; `build.sh` makes the binaries from
these sources.

## Security (repo rule `.claude/rules/public-surface-security.md`)

- The payload is RAM-only; the rollback (power-cycle) is designed in and needs no file to restore.
- No remote control: the daemon opens no network port and executes nothing that arrives over the air; parameters
  from the radio are treated as data.
- No new exploit is shipped or carried; entry is a root adb the owner already holds.
- Binaries are built from the committed sources by `build.sh`, with the radio-hook ITCM/entry assertions; no
  third-party prebuilt binaries are accepted.
- Device change needs the user's consent (`--accept-risk`) and a designed rollback (power-off = stock).
