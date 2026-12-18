# Shramko Analog FPV Link v0.6.0 - DJI Goggles N3 module

Analog 5.8 GHz FPV in the **DJI Goggles N3** (`ro.build.product` = `e3t_zv300`), on firmware **01.00.0900**,
received by the goggles' own Sparrow2 radio - no external receiver. This module is the N3 half of the v0.6.0
package; the maintainer's dispatcher (`release/v0.6.0/analog_cli.py`) routes each goggles model to its module by
`ro.build.product` and runs this entry for the N3.

> **NOT verified on N3 hardware by us.** There is no DJI Goggles N3 on the maintainer's bench. The Permanent
> mechanism is the one the **analog-n3** owners verified on firmware 01.00.0900; **we have not run it live**. The
> on-goggles binaries are built from the sources in [`source/`](source/) and are **not** committed to the
> repository. Please help verify on real hardware in
> [issue #73](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73).

## Two modes: Permanent (default) and Try

**Permanent** (`install`) is the default, because it is what users asked for: Analog is set up once and **keeps
working after a reboot**. **Try** (`try`) is a one-off test that lives only in RAM and is gone at the next power
cycle.

### Permanent - what it writes, and how it is undone

`install` edits **14 bytes** of the goggles' **own** `/vendor/lib64/gps.default.so` so that `dji_sys` loads a tiny
boot trigger (`/vendor/b.so`) at power-on, which starts Analog. Before it changes anything it **backs up the stock
file** - on the goggles and on the PC (`--out/backup`) - and records its **SHA-256**. `remove` restores that exact
stock file and **verifies the SHA-256** before reporting success, then deletes everything of ours.

Paths a Permanent install touches (also in the result JSON `writes`):

| Path | Change | Undone by `remove` |
|---|---|---|
| `/vendor/lib64/gps.default.so` | 14 bytes changed (boot hook) | restored from the backup, **SHA-256 verified** |
| `/vendor/odji/gps.default.so.stock` | new: the stock backup | deleted (after it restores the stock file) |
| `/vendor/b.so` | new: boot trigger (`source/boot/n3_boot.c`) | deleted |
| `/vendor/odji_boot.sh` | new: boot launcher (`source/boot/odji_boot.sh`) | deleted |
| `/vendor/odji/` | new: `s2_sdr_daemon`, `s2_usb3_ctl`, `die_probe`, `s2_rf_switch.sh`, `mods/`, `VERSION` | deleted |
| `/data/local/tmp/odji/` | runtime state: `.boot_id`, `DISABLED` kill-switch, logs | deleted |

`gps.default.so` is DJI's own binary: the owner patches **their own copy** with
[`source/boot/patch_gps_hook.py`](source/boot/patch_gps_hook.py) (it only accepts the known N3 01.00.0900 stock,
md5 `3d16501d…`, and produces the known patched file, md5 `18512db0…`). **We never ship DJI's binary.** If
`/vendor/lib64/gps.default.so` on the goggles is not that known stock, `install` refuses and changes nothing.

`boot-off` keeps the install but stops Analog starting at boot (a `DISABLED` marker); `boot-on` re-enables it.

### Recovery if the goggles will not boot

The stock `gps.default.so` is kept on the goggles (`/vendor/odji/gps.default.so.stock`) **and** on the PC
(`--out/backup/gps.default.so.stock`, with a `manifest.json` holding its SHA-256), so `remove` can always restore
it. If a change ever leaves the goggles unable to boot, **reflash the stock firmware with DJI Assistant 2**. (DJI
removes old versions from the downgrade list, which is why the backup is kept in two places.)

### Try - 100% volatile (RAM)

`try` deploys everything under `/data/local/tmp/odji/` and writes **no** `/vendor` or `/system`; **switching the
goggles off and on restores 100% stock DJI**. `end` stops it now and reverts the radio.

## Entry onto the goggles: a root adb you already have

The N3's adb is **not** root by default, and **v0.6.0 ships no new exploit** and carries none. It uses a root adb
already open on firmware 01.00.0900 - for example the one the owner opens with Shramko Goggles Link's experimental
N3 path, or their own method. When adb does not see a **rooted** N3 on **01.00.0900**, every verb refuses and
writes nothing.

## The CLI (menu-cli/1)

`analog_cli_n3.py` speaks the same protocol and prints the same JSON object as the Goggles 3 entry
(`docs/goggles-link-contract.md`) - it also carries `message` (a copy of `text`) and `model` for the dispatcher,
and an extra `n3` field (`{model, ready, perm_ready, reason, firmware_want, …}`). Unknown options are accepted and
ignored (contract forward-compatibility), and when the dispatcher already holds the goggles lock it sets
`ANALOG_LOCK_HELD=1` and this module does not take its own lock.

```
python -X utf8 -I analog_cli_n3.py status                         read-only: what is on the N3, and if it is ready
python -X utf8 -I analog_cli_n3.py install  --accept-risk         Permanent: boot hook, survives reboot
python -X utf8 -I analog_cli_n3.py remove   --accept-risk         restore 100% stock (SHA-256 verified), delete ours
python -X utf8 -I analog_cli_n3.py boot-off --accept-risk         keep the install, do not start at power-on
python -X utf8 -I analog_cli_n3.py boot-on  --accept-risk         start at power-on again
python -X utf8 -I analog_cli_n3.py try      --accept-risk         Temporary (RAM): ANALOG until power-off
python -X utf8 -I analog_cli_n3.py end      --accept-risk         stop the Temporary now, revert the radio
```

Every verb but `status` needs `--accept-risk`. `n3.reason` values: `ok`, `no_device`, `more_than_one_device`,
`not_n3`, `wrong_firmware`, `needs_root_adb`, `unknown_gps`, `payload_not_built`, `not_installed`,
`verb_not_in_n3_v0_6_0`. `usb-off/on`, `pause` and `resume` are not implemented for the N3 in v0.6.0 and refuse
with a plain line (the dispatcher tolerates a refusal).

## Building the payload from source

```
bash source/build.sh                       # the RAM/SDR payload and the mod .so set -> bin/
bash source/boot/build_daemon.sh           # the boot trigger b.so -> bin/b.so (zig, aarch64)
python source/boot/patch_gps_hook.py add  /path/to/your/stock/gps.default.so  bin/gps.default.so.patched
```

The radio hooks need the GNU Arm bare-metal toolchain (`arm-none-eabi-gcc`): clang/zig code overflows the
Cortex-M7 ITCM hole, so they cannot build those hooks. The Linux-side daemon/control/probe, the bionic mod `.so`
set, and the `-nostdlib` boot trigger `b.so` build with an aarch64 compiler (NDK clang; `b.so` also builds with
zig). The patched `gps.default.so` is produced by the owner from their **own** goggles' stock file; it is never
shipped. When any of these are absent, `install`/`try` refuse with `payload_not_built` and write nothing.

## Sources and licences

`source/` holds the C/scripts we build, ported from (all compatible with the repository's AGPL-3.0-or-later):
- **TamairNV/analog-n3** - GPL-3.0-or-later - the N3 port of AnalG3N: the live analog daemon, CVBS decoder, AP/CP
  hooks, UI mods, volatile launcher **and the Permanent boot mechanism** (`source/boot/`). Base.
- **LAP87/OpenDJI** - MIT - Sparrow2 SDR groundwork (the N3 shares the Sparrow2 radio with the Goggles 3).
- **nitinbngowda/OpenN3Display** - GPL-3.0-or-later - the N3-specific analog display/radio research (verified by
  its author on 01.00.0900); referenced for the picture path and pinned in [`NOTICE.md`](NOTICE.md).

See [`NOTICE.md`](NOTICE.md). We do **not** ship any third-party prebuilt binary or DJI binary; `build.sh` and the
owner's own build make the binaries from these sources.

## Security (repo rule `.claude/rules/public-surface-security.md`) - points 1-9 OK

- **Downloads/updates:** no "latest" fetch; the owner builds from pinned sources. The one stock file we touch is
  identified by md5 before any change and restored by **SHA-256** on `remove`.
- **No remote control:** the daemon opens no network port and executes nothing that arrives over the air; radio
  parameters are data, not commands. The boot trigger only acts inside `dji_sys`, honours the `DISABLED`
  kill-switch, and runs at most once per boot.
- **Radio firmware is not persistently written.** The RF switch (`source/sdr/s2_rf_switch.sh`) stages the
  Sparrow2's **own** DJI stock images into the radio's **volatile RAM** over its BootROM/LK - the way DJI loads the
  radio at every boot - and then patches only RAM registers, each after a guarded read-back of the expected value.
  It writes **no** persistent radio partition, **no** OTP and **no** goggles bootloader; a power cycle re-stages
  DJI stock. (`scan_contribution` flags `brload`/`bootarea.img`/`fbflash` here for device-safety review - these are
  the volatile-RAM staging path, not a persistent flash.) The only persistent change this module makes is the
  14-byte `gps.default.so` boot hook and the `/vendor/odji/` payload, both backed up and reversible above.
- **Binaries:** built from the committed sources (and the owner's own stock) with the radio-hook ITCM/entry
  assertions; **no third-party prebuilt binaries**, no DJI binary shipped.
- **CI/repo/site:** unchanged by this module.
- **Untrusted text:** issue/field reports are treated as data.
- **Leaks:** no serials, e-mails, tokens or user paths in the module.
- **User's device:** every change needs consent (`--accept-risk`), has a designed, SHA-256-verified rollback
  (`remove`), keeps the stock file in two places, and documents reflash via DJI Assistant 2 as the last resort.
