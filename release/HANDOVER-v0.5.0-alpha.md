# v0.5.0-alpha: handover (work in progress, 13 December 2026)

This branch, `release/v0.5-menu-1600`, holds the v0.5.0-alpha package: ANALOG in DJI Goggles 3's own menu, firmware
01.00.1600, with two modes (`try` = Temporary, `install` = Permanent). It is **not released yet**. This file is for
whoever continues; delete it before the merge to main.

## Where everything is

- **Package:** `release/v0.5/` (README, NOTICE, LICENSE, `analog_menu.sh`, SHA256SUMS, `menu/`).
  - `menu/orchestrator/` holds copies of Shramko Goggles Link's analog menu module, from the PR branch
    `feat/analog-menu-switch` at commit `fcaca3a` ([PR #344](https://github.com/AndriiShramko/shramko-goggles-link/pull/344)).
    Two docstrings there have a serial number masked.
  - `menu/goggles-mods/dist-tinkerglass/` holds tinkerglass's pinned bundle (commit `f5042f0`), with its LICENSE and
    NOTICE.
- **Zip builder:** `release/build_zip_v0.5.py` (not run yet).
- **Release notes:** `release/RELEASE_NOTES-v0.5.0-alpha.md`.
- **Root README and `docs/STATUS.md`** are already updated, but carry three placeholders:
  - `ZIP_SHA`: the zip's sha256;
  - `BOOT_EVIDENCE` (STATUS) and `BOOT_LINE` (release notes): the result of the power-off and on check below.
- **Goggles Link PR #344** is open for the maintainer. Do not merge it from here.

## What is checked (DJI Goggles 3, 01.00.1600, 13 December)

- An independent safety review returned HOLD on the first version. All findings were fixed in `cc08718` and
  `fcaca3a`; the re-check says SHIP.
- **Same boot, fixed code:** try, install over the try (refused), end, install, then try / end / install over
  Permanent (refused), then remove. After remove, the start files were stock (empty), nothing was mounted, and no
  folders were left.
- **Across a real power-off and on (14:02):** Permanent was installed with the fixed code, and after the power-on it
  started by itself:
  - SELinux was permissive;
  - `/vendor/tinkerglass` and the start file `UP_INFO_BLK_UP_TEST_SAVED_CMD` were there;
  - tinkerglass's processes were running;
  - adb was there without service mode.
- **The package's own guard works:** after a README edit without new SHA256SUMS, every command refused with "the
  files of this release differ from SHA256SUMS.txt". The sums have been recomputed since.
- **From that fresh boot (14:04):**
  - `status` read `on_at_power_on`;
  - `remove` deleted the start file and `/data/tinkerglass`, and the start files were stock again;
  - the version that was running stays in `/vendor/tinkerglass` with no start file until the next power-off (it never
    starts again), so `status` shows `leftovers`;
  - `try` refused ("tinkerglass' USB mode still runs"), and so did `install` ("Remove clears it"). That is right.
- **Goggles now:** nothing starts at the next power-on; one dormant folder `/vendor/tinkerglass/v0.3.0-dev-f5042f0-*`
  is left. After the next power-off and on, `bash analog_menu.sh remove --accept-risk` clears it; then `install` if
  Permanent should stay (Andrey's plan was to leave Permanent installed).

## Steps left

1. Done: the post-boot result is in STATUS, the release notes and the package README. On the next power cycle of
   the goggles: `remove`, then `install` (see "Goggles now").
2. If anything in `release/v0.5/` changed, recompute `SHA256SUMS.txt`:
   ```
   find . -type f ! -name SHA256SUMS.txt ! -name .gitattributes ! -path "./runs/*" | sort | sed 's|^\./||' | while read f; do echo "$(sha256sum "$f" | cut -d' ' -f1) *$f"; done > SHA256SUMS.txt
   ```
3. Commit, then run `python -X utf8 -I release/build_zip_v0.5.py <out dir>` and put its sha256 in place of `ZIP_SHA`.
   Commit again (the zip is built from HEAD, and the sums do not cover the root README).
4. Secrets scan; delete this file; open a PR to main; wait for CI (security sandbox); merge.
5. `gh release create v0.5.0-alpha --prerelease` with the zip and `RELEASE_NOTES-v0.5.0-alpha.md`. Download the asset
   again and check its sha256. Do not make it Latest: the Goggles Link button reads `releases/latest` and expects the
   one-click layout.
6. If PR #344 gets a new commit, copy the changed modules into `menu/orchestrator/` again, mask the serial, update the
   commit hash in NOTICE.md, README.md and the head of `analog_menu.sh`, and recompute the sums.
