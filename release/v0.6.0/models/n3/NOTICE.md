# v0.6.0 N3 module: licences, notices and source

This module is free software under the GNU General Public License v3.0 or later (`LICENSE`), the licence of the
upstream it is ported from. It is distributed within this repository (AGPL-3.0-or-later): GPL-3.0 and MIT code
combine with AGPL-3.0 for conveying.

**NOT verified on DJI Goggles N3 hardware by us.** There is no N3 on the maintainer's bench. The Permanent boot
mechanism is the one the analog-n3 owners verified on firmware 01.00.0900; we have not run it live. The on-goggles
binaries are built from the sources in `source/` (and, for the Permanent `b.so` and the patched `gps.default.so`,
from the owner's own goggles) and are not committed here; N3 owners verify (issue #73).

| Files | Licence | Source |
|---|---|---|
| `analog_cli_n3.py` | AGPL-3.0-or-later | the file itself (this repository) |
| `source/build.sh` | AGPL-3.0-or-later | the file itself (this repository) |
| `source/sdr/**` (SDR daemon, CVBS decoder, Sparrow2 AP/CP hooks, `s2_usb3_ctl`, `die_probe`, `s2_rf_switch.sh`, volatile launcher) | GPL-3.0-or-later; parts © LAP87 under MIT | [TamairNV/analog-n3](https://github.com/TamairNV/analog-n3) commit `9c30240c25d56816880b861e708bebcf296d3dd3` (branch `n3-port`), copied unchanged except line endings normalized to LF |
| `source/mods/**` (the odji loader and the UI/SDR mods we load) | GPL-3.0-or-later | same analog-n3 commit, LF-normalized |
| `source/boot/**` (`n3_boot.c` -> `/vendor/b.so`, `odji_boot.sh`, `patch_gps_hook.py`, `build_daemon.sh`) - the **Permanent** boot mechanism | GPL-3.0-or-later | same analog-n3 commit (`n3boot/`), LF-normalized |
| `source/LICENSE.analog-n3`, `source/LICENSE.MIT`, `source/mods/LICENSE`, `source/mods/NOTICE` | GPL-3.0 / MIT | the upstream licence and notice texts, kept whole |

Only text sources are vendored. No third-party prebuilt binary, no DJI binary, no media and no root-exploit
tooling from the upstream repositories are shipped. `source/build.sh`, `source/boot/build_daemon.sh` and the
owner's `patch_gps_hook.py` make the binaries from these sources.

## Notices we keep

- **TamairNV/analog-n3** - GPL-3.0-or-later. The N3 port of AnalG3N: a live analog receiver, the FM-CVBS daemon,
  the Sparrow2 AP/CP hooks, the native "Analog FPV" UI mods, and the Permanent `/vendor` boot mechanism
  (`n3boot/` -> `source/boot/`). Base of this module. Upstream `LICENSE` (GPL-3.0) is kept in
  `source/LICENSE.analog-n3`.
- **LAP87/OpenDJI** - MIT, Copyright (c) 2026 LAP87. The Sparrow2 SDR groundwork (`s2_usb3_ctl.c`,
  `die-usb/die_probe.c` and the radio hook lineage) that the N3 analog path builds on; the N3 shares the Sparrow2
  radio with the Goggles 3. Pinned at commit `f9c889b84ccae71b6c5e5f67df78c19d3c1a7d20`. The MIT text is kept in
  `source/LICENSE.MIT`.
- **nitinbngowda/OpenN3Display** - GPL-3.0-or-later (its own code; files taken from OpenDJI/djAI stay MIT). The
  N3-specific analog display and radio research (the author reports a live native 5.8 GHz analog picture on N3
  firmware 01.00.0900). Pinned at commit `38f6c0dcd09d975707f760bfec55e35827adbafa` (branch `main`) - the GPL-3.0
  current main; **not** its earlier v0.4.0/v0.4.1 tags, which were PolyForm Strict. Referenced for the N3 picture
  path; any code taken from it is built from source with this attribution, never its prebuilt binaries.
- **AnalG3N** - GPL-3.0-or-later (upstream of analog-n3 and of OpenN3Display's `sdr/`; files taken unmodified from
  OpenDJI stay MIT © LAP87).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized
or endorsed by DJI.
