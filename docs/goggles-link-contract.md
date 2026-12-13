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
- Order in the program: size cap (256 KiB), then the signature over the fetched bytes, then ASCII JSON parsing, then
  the rules below. Nothing from an unverified file is used, logged as fact or shown.
- `serial` only grows. The program stores the highest serial it has verified. A channel with a lower one is refused,
  and the program keeps its cache.

## The file

ASCII JSON, keys sorted, one-space indent. Top level has exactly these keys:

| key | value |
|---|---|
| `type` | `"shramko-analog-channel"` |
| `contract` | `1` |
| `serial` | whole number from 1, grows with every publication |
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
| `entry` | `{"kind", "path", "protocol"}`, see below. `path` is from the zip's root |
| `min_ggl_version` | the oldest Goggles Link that may run it, `1.7.1` |
| `headline` | up to 120 characters |
| `status_text` | up to 300 characters |
| `limits` | up to 6 lines of up to 200 characters |
| `notes_url` | starts with `https://github.com/AndriiShramko/shramko-analog-fpv-link/` |

Statuses:
- **recommended**: the first one of a firmware is the default, and the big button runs it.
- **test** and **old**: listed under "Other versions" with their label.
- **withdrawn**: never shown and never run, even from the cache.
- A visible test button is allowed only for `status: test` with `modes` exactly `["temporary"]`. Never for a version
  with `permanent`.

Texts are shown as plain text only (textContent): no HTML or Markdown, no links except `notes_url`. Each firmware
has at least one recommended version.

## The zip

- Download only from `zip_url`, refuse a size above `zip_size`, compare size and sha256, then unpack into the
  program's own folder.
- Refuse members with `..`, an absolute path, a drive letter or a backslash, and anything but plain files and
  folders (no links).
- Run `entry.path` from that folder.

## Entry protocols

### `menu-cli/1` (v0.5.1 and later, firmware 01.00.1600)

`{"kind": "python", "path": "analog-v0.5.1-alpha/v0.5.1/analog_cli.py", "protocol": "menu-cli/1"}`

```text
python -X utf8 analog_cli.py <verb> --json [--accept-risk] --adb <the program's adb> [--ggl-setup <installer>]
```

- Python 3.9 or newer, standard library only.
- A program without its own Python runs `analog_menu.ps1 <verb> -Json [-AcceptRisk] [-GogglesLinkSetup <exe>]` in the
  same folder. It downloads a pinned adb and Python embed (SHA-256 in `tools.json`) once and calls the same CLI.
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
  - its own `SHA256SUMS.txt` and the pinned tinkerglass bundle;
  - the lock `%TMP%\shramko-analog-goggles.lock`;
  - that DJI Assistant 2 is not running;
  - that exactly one adb device is connected, and that it is a Goggles 3;
  - service mode: only when adb sees nothing, through a Shramko Goggles Link installer 1.6.6 to 1.7.0 checked by
    SHA-256.
- Output: log lines on stderr. The last stdout line is one JSON object:
  `{"contract", "protocol", "version", "verb", "ok", "code", "text", "state", "run_dir", "result", "tinkerglass_usb"}`.
  - `code`: `done`, `failed`, `needs_risk`, `refused`, `busy`, `tampered`, `needs_service_mode` or `not_goggles3`.
  - `state`: `not_installed`, `temporary_until_power_off`, `on_at_power_on`, `installed_not_at_power_on`,
    `turned_off`, `paused_after_failed_starts` or `leftovers`.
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

Order agreed on 13 December 2026:
1. **Permanent from the program is `install`, then `usb-off` at once.** ANALOG stays in Select Aircraft, and after the
   next power-on the USB stays as DJI sets it, so Goggles Link keeps working with these goggles.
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
   - It takes the published serial + 1.
   - It writes the two files and verifies them.
5. Put the two files on the `channel` branch and push.
6. Check the result the way the program does: `python -X utf8 -I release/channel/verify_channel.py --zips`. A release
   page on GitHub does not count as that check.
7. Purge jsDelivr: `https://purge.jsdelivr.net/gh/AndriiShramko/shramko-analog-fpv-link@channel/analog-channel.json`.

To withdraw a bad version, set `status: withdrawn` and publish with a new serial. Deleting the release does not take
it out of the programs' caches.
