# Shramko Goggles Link and the analog channel: contract 1

How [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) learns which Shramko Analog FPV Link
versions exist for which goggles firmware, and how it runs them. A new analog version reaches the program by a new
signed channel file, with no new Goggles Link release. Agreed by both projects on 13 December 2026.

Tools: `release/channel/channel_lib.py` (every rule below in code), `sign_channel.py`, `verify_channel.py`, tests in
`release/tests/test_channel.py`.

## Where the channel is

Two files on the `channel` branch of this repository:

- `https://raw.githubusercontent.com/AndriiShramko/shramko-analog-fpv-link/channel/analog-channel.json` and `.sig`
- the same through jsDelivr, as a fallback: `https://cdn.jsdelivr.net/gh/AndriiShramko/shramko-analog-fpv-link@channel/analog-channel.json`
  and `.sig`. The CDN can lag by hours.

The program reads both and keeps the valid one with the highest `serial`. GitHub's "latest release" is not used: it
skips pre-releases, and every analog release so far is one.

## Signature

- Ed25519 over `b"shramko-analog-channel/1\n"` followed by the file's bytes exactly as fetched. The prefix keeps a
  channel signature from ever passing as a signature of anything else, and the reverse.
- `.sig` is the 64 raw signature bytes.
- Trusted public keys (32 raw bytes, hex). One valid signature is enough:

  | name | key |
  |---|---|
  | `mainpc-2026-12` | `e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071` |
  | `laptop-2026-12` | `a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400` |

  Another set of keys means a new `contract` number.
- A channel that offers a version with `permanent` in `modes` (not withdrawn) is accepted only when `mainpc-2026-12`
  signed it. The laptop key can publish Temporary versions and withdrawals only.
- Where the keys are: each one is a 32-byte seed in a file outside git, on the maintainer's main PC (`mainpc`) and
  laptop (`laptop`), with a copy in the maintainer's offline secrets archive. No CI, server or other person holds one.
- A leaked key is revoked by a new `contract` number with a new key set, shipped in a Shramko Goggles Link release.
  The program keeps its highest serial per contract, so a serial the leaked key pushed up does not block the new
  contract. Until users update:
  - the laptop key cannot publish a Permanent version;
  - every signature can be checked against the public `channel` branch history, where a channel that was never
    pushed there stands out.
- Order in the program: size cap (256 KiB), then the signature over the fetched bytes, then ASCII JSON parsing, then
  the rules below. Nothing from an unverified file is used, logged as fact or shown.
- `serial` only grows.
  - The program stores the highest serial it has verified, together with the SHA-256 of those bytes, per `contract`
    number.
  - A channel with a lower serial is refused, and so is the same serial with other bytes. The program then keeps its
    cache.
  - Each Goggles Link release carries the serial that was live when it was built, as the floor for a fresh install.
    So an old signed channel replayed to a new user cannot bring back a version withdrawn before that release.
- The channel has no expiry date on purpose. A forgotten re-signing would switch the panel off for everyone. Stale
  copies are handled by the serial, the floor above and `withdrawn`.

## The file

ASCII JSON, keys sorted, one-space indent, in exactly the form `channel_lib.dump` writes. Our tools refuse any
other form. A program may skip that check: it trusts the signature. Top level has exactly these keys:

| key | value |
|---|---|
| `type` | `"shramko-analog-channel"` |
| `contract` | `1` |
| `serial` | whole number from 1 to 9999999999 (at most 10 digits), grows with every publication |
| `published` | UTC, `2026-12-13T15:00:00Z` |
| `firmwares` | list, one entry per goggles firmware |

A firmware entry has exactly `name`, `incremental` and `versions`. The program reads `ro.build.version.incremental`
from the goggles and picks the entry with that `incremental`. Known pairs: `01.00.1600` = `38460`, `01.00.1400` =
`32055`. Goggles with any other firmware get no analog version. The panel shows 01.00.1600 first.

A version has exactly these keys:

| key | value |
|---|---|
| `version` | `v0.5.1-alpha` |
| `status` | `recommended`, `test`, `old` or `withdrawn` |
| `modes` | list of `temporary`, `permanent` |
| `colour` | true or false |
| `zip_url` | starts with `https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/download/` |
| `zip_size`, `zip_sha256` | checked against the downloaded bytes before unpacking |
| `entry` | `{"kind", "path", "protocol"}`, see below. `path` is from the zip's root and ends in `analog_cli.py` (menu-cli/1) or `_oneclick/launcher.ps1` (oneclick/1) |
| `min_ggl_version` | the oldest Goggles Link that may run it, `1.7.1`, compared as numbers |
| `headline` | up to 120 printable ASCII characters (no line breaks, tabs or text-direction marks) |
| `status_text` | up to 300 printable ASCII characters |
| `limits` | up to 6 lines of up to 200 printable ASCII characters |
| `notes_url` | starts with `https://github.com/AndriiShramko/shramko-analog-fpv-link/`, then a plain path (letters, digits, `._-/`, no `.` or `..` parts) and an optional `#anchor` |
| `adb_version` | what `adb version` printed for the adb the version was tested with, e.g. `37.0.3-16887417`. The program shows Start only when its own adb prints the same |
| `writes` | sorted list of 1 to 32 absolute paths on the goggles that the version writes, creates, renames, mounts over or deletes, across all its verbs (also `remove` and `tgd uninstall --purge`). A path ending in `/` is a folder and all under it; any other path is one file. The program runs a version only when every entry is inside its own allowed list. Kernel interfaces the version writes (SELinux mode, USB gadget, properties) are not storage and are named in `limits` and the release notes |

Statuses:
- **recommended**: the first one of a firmware is the default, and the big button runs it.
- **test** and **old**: listed under "Other versions" with their label.
- **withdrawn**: never shown and never run for `try` or `install`, even from the cache. A firmware may have every
  version withdrawn: the panel then offers no version for it.
- **What may run.** The program runs `try` and `install` only for a version that the highest verified channel lists
  for the goggles' firmware and does not withdraw. A cached package that the channel no longer lists is not run.
- A visible test button is allowed only for `status: test` with `modes` exactly `["temporary"]`. Never for a version
  with `permanent`.

Texts are shown as plain text only (textContent): no HTML or Markdown, no links except `notes_url`. A firmware with
any version that is not withdrawn has at least one recommended version.

**Goggles that already have analog installed**:
- The program runs `status`, `end`, `remove`, `boot-off` and `usb-off` with the firmware's recommended `menu-cli/1`
  entry. Every recommended `menu-cli/1` version can do these on installs made by any earlier version.
- If the firmware has no recommended version left (all withdrawn), the program may run only those five verbs from
  the cached package of the version that made the install. Then the pilot can always take it off.

## The zip

- Download only from `zip_url`, refuse a size above `zip_size`, compare size and sha256.
- Unpack into a new, empty folder of the program's own, named by `zip_sha256`.
- Refuse these members:
  - with `..`, `.`, an absolute path, a drive letter or a backslash;
  - with a part that ends in a dot or a space, or that is a Windows device name (`CON`, `NUL`, `COM1`, ...);
  - two names that are one file on Windows (compared without case);
  - an Info-ZIP unicode path field (0x7075) or comment field (0x6375);
  - anything but plain files and folders (no links).
- Check the names your own unzipper will write, not only a library's list. The local header's name must equal the
  central directory's. `channel_lib.check_zip` does all of this.
- Run `entry.path` from that folder. Check the zip's sha256 again before each run from the cache.

## Entry protocols

### `menu-cli/1` (v0.5.1 and later, firmware 01.00.1600)

`{"kind": "python", "path": "analog-v0.5.1-alpha/v0.5.1/analog_cli.py", "protocol": "menu-cli/1"}`

```text
python -X utf8 analog_cli.py <verb> --json [--accept-risk] --adb <the program's adb> [--ggl-setup <installer>]
  [--expect-device <adb serial>] [--expect-incremental <ro.build.version.incremental>] [--label <run label>]
  [--no-service-mode]
```

- `--no-service-mode`: the program turns service mode on itself before it calls the CLI, and always passes this. When
  adb sees no device, the CLI then answers `needs_service_mode` (exit 3) at once. It starts no installer and does not
  look in Downloads. Without it, a run by hand keeps the fallback described below.

- `--expect-device` and `--expect-incremental`: the program passes the serial and firmware build it showed the user.
  A serial is 1 to 64 of `A-Z a-z 0-9 . _ : -` and does not start with `-`, a build 1 to 12 digits; anything else exits 64 before any work, and a
  device whose own serial is outside that set is refused with `not_goggles3`. `analog_menu.ps1` checks the same before
  it starts Python, because Windows PowerShell 5.1 does not escape quotes inside arguments.
  The CLI refuses with `wrong_device` before any change when the one adb device is another one.
- `--label`: 1 to 40 of `A-Z a-z 0-9 . _ -`. It goes into `label` in the result and into the run folder's name.

- Python 3.9 or newer, standard library only. Run it by full path with `-X utf8 -I`.
- A program without its own Python runs `analog_menu.ps1 <verb> -Json [-AcceptRisk] [-GogglesLinkSetup <exe>]
  [-ExpectDevice <serial>] [-ExpectIncremental <build>] [-Label <label>] [-NoServiceMode]` in the same folder. It downloads a pinned adb and Python embed (SHA-256 in `tools.json`) once and calls the same CLI.
- Verbs:
  - `status`: read-only.
  - `try`: Temporary, until power-off.
  - `end`: ends a Temporary or clears what an earlier one left.
  - `install`: Permanent.
  - `remove`: takes Permanent off.
  - `boot-off` and `boot-on`: start at power-on or not.
  - `usb-off` and `usb-on`: see the tinkerglass USB mode section below.

  Every verb except `status` needs `--accept-risk`. The program passes it only after the user agreed in its window.
- What the CLI checks before it works:
  - its own `SHA256SUMS.txt` and the pinned tinkerglass bundle, and that the package holds no file Python or Windows
    could run (`.py`, `.pyc`, `.pth`, `.dll`, `.exe`, `.ps1`, `.cmd`, ...) that `SHA256SUMS.txt` does not list, outside
    `runs/` (`tampered`). It writes no `.pyc` into the package and never reads one from it. Keep your own files outside
    the unpacked folder;
  - the lock `%TMP%\shramko-analog-goggles.lock`. A lock left by a CLI of ours whose process is gone is taken over;
    any other one answers `busy`;
  - for every verb except `status`, that DJI Assistant 2 is not running, whatever adb sees;
  - that exactly one adb device is connected, that it is a Goggles 3, and that it is the expected one;
  - service mode: only when adb sees nothing and `--no-service-mode` is not given, through a Shramko Goggles Link
    installer 1.6.6 to 1.7.0 checked by SHA-256.
- Output: log lines on stderr. The last stdout line is one JSON object:
  `{"contract", "protocol", "version", "verb", "ok", "code", "text", "state", "run_dir", "result", "tinkerglass_usb",
  "stock_now", "needs_power_cycle", "firmware", "pinned_bundle", "label"}`.
  - `code`: `done`, `failed`, `needs_risk`, `refused`, `busy`, `tampered`, `needs_service_mode`, `not_goggles3` or
    `wrong_device`.
  - `state`: `not_installed`, `temporary_until_power_off`, `on_at_power_on`, `installed_not_at_power_on`,
    `turned_off`, `paused_after_failed_starts`, `firmware_changed` or `leftovers`.
    - `firmware_changed`: DJI firmware was updated after the install. tinkerglass then skips its start at every
      power-on, and `boot-on` does not help. The program offers `remove`, then `install`.
  - After every verb that reached the goggles, the CLI reads their state again (read-only), after a `failed` one too:
    - `stock_now`: true when nothing of ours runs or is left right now, and the USB is DJI's.
    - `needs_power_cycle`: true when the goggles will settle to another state at the next power-on. Examples: a
      Temporary that still runs, a removed version still in memory, or a USB mode that changes at power-on. The
      program then asks the pilot to switch the goggles off and on.
    - `tinkerglass_usb.now` comes from the goggles' `sys.usb.config`.
  - `firmware`: the goggles' `ro.build.version.incremental`, for example `38460`.
  - `pinned_bundle`: the tinkerglass version this package installs (`0.3.0-dev-f5042f0`).
  - `null` in these fields means the CLI stopped before it could read them.
  - Exit codes: 0 done, 1 failed, 2 needs_risk, 3 refused, 64 usage.
- Each run leaves `result.json` and its log in `run_dir`.

### `oneclick/1` (v0.3.1 and v0.4.2, firmware 01.00.1400)

`{"kind": "powershell", "path": "Shramko-Analog-FPV-Link-oneclick-v0.4.2-alpha/_oneclick/launcher.ps1", "protocol": "oneclick/1"}`

```text
powershell -NoProfile -ExecutionPolicy Bypass -File <path> -AcceptRisk -NoPause [-GogglesLinkSetup <exe>]
  [-Minutes 1..60] [-Channel R1] [-StopOnly] [-ToolsDir <folder>]
```

- Output is text only, with exit code 0 or 1. It opens a second window for the session.
- The temporary mode on 01.00.1400 is a session held by the PC for N minutes, then it is undone. There is no "until
  power-off" mode here.
- It uses its own adb, r37.0.3 from `tools.json`. Leave the program's adb alone while the session runs.

## tinkerglass' USB mode: the order for the program

The Permanent mode is [tinkerglass](https://github.com/tinkerglass-org/tinkerglass)'s install with our analog module.

With tinkerglass' USB mode enabled (its default), a start at power-on switches the goggles' USB to tinkerglass'
layout:
- the same 2CA3:0020, but `REV_0540` where DJI has `REV_0504`;
- its control and video interfaces next to DJI's mass storage, bulk and ADB.

Goggles Link stops on goggles in that layout, so that two owners never share one USB. In that layout adb is there
without service mode, so the CLI still works.

In that layout any program on the PC can also write or delete files on the goggles through tinkerglass' link
(everything except `/system` and `/vendor`, `/cache/upgrade_test` included), with no pairing. So `install` turns the
USB mode off itself, after a healthy start; only `usb-on` turns it on, and its result text says what that opens.

Order agreed on 13 December 2026:
1. **Permanent from the program is `install`.** It leaves tinkerglass' USB mode off (`tinkerglass_usb.at_power_on`
   false), ANALOG stays in Select Aircraft, and after the next power-on the USB stays as DJI sets it, so Goggles Link
   keeps working with these goggles. A `usb-off` right after it is harmless and changes nothing.
2. **When the program's tinkerglass guard stops it**, the program runs `status --json` and reads
   `"tinkerglass_usb": {"now", "at_power_on"}`.
   - If `at_power_on` is true, it offers one button, `usb-off` (undone by `usb-on`).
   - Then it asks the pilot to switch the goggles off and on.
3. `usb-off` and `usb-on` act from the next power-on only. `end`, `remove` and `boot-off` do not change the USB of the
   current power-on either.

## What the program never does

- It never writes to the goggles itself: the package's entry does that, after the user's consent.
- It never runs a withdrawn version, a zip that fails its checks, or anything from a channel that fails its
  signature.
- It never needs a browser, a website or unpacking by hand.

## Publishing a version (analog maintainers)

1. Release the version on GitHub. A pre-release is fine.
2. Download its asset and check its sha256.
3. Edit `release/channel/channel-source.json`: add the version, and set the statuses of the others.
4. Sign: `python -X utf8 -I release/channel/sign_channel.py release/channel/channel-source.json --out <folder>`.
   - It downloads every zip that is not withdrawn and checks it.
   - It takes one above the highest serial on the raw address, the CDN and every commit of the `channel` branch.
   - It writes the two files and verifies them.
5. Put the two files on the `channel` branch and push.
6. Check the result the way the program does: `python -X utf8 -I release/channel/verify_channel.py --zips
   --min-serial <the serial you signed>`. A release page on GitHub does not count as that check.
7. Purge jsDelivr: `https://purge.jsdelivr.net/gh/AndriiShramko/shramko-analog-fpv-link@channel/analog-channel.json`.

To withdraw a bad version, set `status: withdrawn` and publish with a new serial. Deleting the release does not take
it out of the programs' caches.
