# Shramko Analog FPV Link v0.5.4-alpha

A fix of v0.5.3-alpha for DJI Goggles 3 on firmware 01.00.1600. Alpha: for the bench and for testing, never fly with it.

`analog-v0.5.4-alpha.zip` — sha256 `702c6aa5ff2c62fe68883eed7a6f8995dde1024484f4716cfea57c9f4ced18ab`, 1731470 bytes

## What was broken

Over a live analog picture you open the goggles' analog menu (quick bar > Search), see the channels, and cannot move
through the list. While a search runs (about 13 s) the menu showed the list of the last search and ignored every
button but BACK.

## What changed

- The joystick moves over the list while the search runs.
- OK during the search shows "Searching: OK works when it ends".
- After the search the selection stays on the same channel when the new list has it (or on the All channels row).

Only the analog mod's channel menu changed: in the tinkerglass bundle this package installs, now
`tinkerglass-0.3.0-dev-f5042f0-shramko1.zip`, one program (`mods/analog/bin/channels`) is rebuilt from tinkerglass
commit f5042f0 with our patch. Every other file is the one of v0.5.0 to v0.5.3. The patch, the hashes and how it was
built are in the package, `menu/goggles-mods/dist-tinkerglass/`.

## What stays the same

The receiver and the picture, Temporary and Permanent (`try`/`end`, `install`/`remove`), `pause`/`resume`, the start
at power-on and what is written on the goggles are as in v0.5.3-alpha. The CLI contract for Shramko Goggles Link
(`menu-cli/1`: verbs, result fields, codes) is unchanged; `pinned_bundle` still says `0.3.0-dev-f5042f0`, the version
tinkerglass itself reports. Release notes of v0.5.3: https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.5.3-alpha

## Upgrade from v0.5.3

As from any older version of this package. The bundle's files differ, so v0.5.4 installs into its own folder and
takes a tinkerglass that v0.5.3 (or v0.5.0 to v0.5.2) installed for an earlier version's:

- **Permanent:** `status` says `ours` false, `ours_reason` `older_ours`, and `install`, `try` and `resume` refuse with
  `not_ours` before any change. Run `remove` with v0.5.4 (it takes it off and puts back the start files from the
  backup), switch the goggles off and on, then `install`. In Shramko Goggles Link: Remove, then Install.
- **Temporary** of v0.5.3 that still runs: it has no backup, so it shows as `other_tinkerglass`. `end` it or switch
  the goggles off and on, then `try` or `install`.

## Credits

tinkerglass by Zuim and its analog mod by MacieGx (AGPL-3.0-or-later), based on toolya — https://toolya.dev — and
natartos by grom-labs. The bundle in this release is modified (by Andrii Shramko on 2026-12-14); the dated notice is in
`menu/goggles-mods/dist-tinkerglass/README.md` and `NOTICE.tinkerglass`.

## Security

security: items 1–9

Checked offline: `release/tests/test_analog_cli_v054.py` (the v0.5.3 cases on v0.5.4, plus checks that only
`channels` differs from the upstream-built bundle and that a v0.5.3 Permanent counts as `older_ours`). Not run on
goggles from this package before this release.
