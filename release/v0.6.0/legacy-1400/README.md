# legacy-1400: the menu-cli/1 entry for the 01.00.1400 colour one-click

`analog_cli.py` lets a program (Shramko Goggles Link) drive the colour one-click session on DJI Goggles 3 with
firmware 01.00.1400: `status`, `try --accept-risk`, `end --accept-risk`, each with `--json` (contract menu-cli/1,
see `docs/goggles-link-contract.md`). It does not copy the one-click: it starts `analog_v04.sh` of the published
v0.4 package (`release/v0.4/`, unchanged) the same way the one-click supervisor does.

- Where the v0.4 package is: next to `analog_cli.py` when a zip is built with both in one folder, otherwise
  `../../v0.4/` (the repository layout).
- `--no-service-mode`: Goggles Link turns service mode on itself and always passes this. When adb sees no device
  the entry then answers `needs_service_mode` (exit 3) at once; it starts no installer and does not look in Downloads.
- Needs Git Bash on the PC (`analog_v04.sh` is a bash script); without it `try` is refused (exit 3).
- `SHA256SUMS.txt` here lists this folder's files; the entry refuses (`tampered`) when they or the v0.4 package's
  `SHA256SUMS.txt` files differ, or when code that no list names lies in either folder.

Before 01.00.1400 gets a Start button in Goggles Link: a channel entry (`python`, `menu-cli/1`) with a new zip,
re-signing, and a run of `status` / `try` / `end` through the Goggles Link panel on 01.00.1400 goggles.

Host tests: `python -X utf8 -m pytest -q release/tests/test_analog_cli_v04.py`.
