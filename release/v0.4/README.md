# v0.4.1-alpha, temporary mode: a colour analog picture in DJI Goggles 3, started from a PC

There are two modes. **The permanent mode** is the main way and is **in progress**: the menu install on firmware
01.00.1600 (based on tinkerglass's install), which stays in the goggles after you switch them off; analog or DJI digital
is chosen in the goggles' own menu. **The temporary mode** is for anyone who is afraid for their goggles: everything it
does is wiped when you switch them off, and nothing stays in them. **This release is the temporary mode for firmware
01.00.1400, from a PC.** On 01.00.1600 the temporary mode will be a RAM-only session in Shramko Goggles Link (coming).
The launcher changed in v0.4.1 and has not yet been run on goggles.

An analog 5.8 GHz drone camera, shown in colour inside DJI Goggles 3 by the goggles' own radio. No receiver module,
nothing soldered. Alpha, **for the bench only, never to fly**. Read [SAFETY.md](../../SAFETY.md) and
[DISCLAIMER.md](../../DISCLAIMER.md) before you run it.

The engine (radio hook, colour decoder, display writer) and the way DJI's screen is hidden come from
[tinkerglass](https://github.com/tinkerglass-org/tinkerglass) by Zuim (AGPL-3.0). This release brings that engine to
firmware 01.00.1400, started from a PC. See [NOTICE.md](NOTICE.md) and [source/PATCHES.md](source/PATCHES.md).

## What works and what does not

| | State |
|---|---|
| Colour picture in the goggles, started from a Windows PC | works |
| Firmware 01.00.1400 (DJI Goggles 3 only) | the only firmware it runs on |
| Choosing analog in the goggles' own menu | permanent mode, in progress |
| Staying in the goggles after power-off | permanent mode, in progress |
| Automatic channel scan | not in v0.4: you give the frequency (v0.3.1 scans, but its picture is grey) |
| PAL camera | not tried with a drone |
| Mac, Goggles 2, Integra, N3 | not supported |
| Latency | not measured yet |

**Is your firmware 01.00.1600?** Then look at [tinkerglass](https://github.com/tinkerglass-org/tinkerglass) itself: it
already adds analog to the goggles' Select Aircraft menu and needs no PC after the install.

## What was checked

13 December 2026, one Goggles 3 on 01.00.1400, one drone with an NTSC camera on R1 (5658 MHz), started from the PC:
a clean colour picture in the goggles. The engine's own counters showed sync 100 %, noise 0 %, losses 0 %, 60 fields
per second, signal −23 to −35 dB; a panel snapshot showed no shifted rows. After each run DJI's radio and stock screen
came back and there were no new crash dumps. That is one drone, one channel, one pair of goggles, on a table.

## You need

- DJI Goggles 3 with firmware 01.00.1400 (the script checks and refuses anything else), a USB data cable.
- A Windows PC with [Git for Windows](https://git-scm.com/download/win) (for Git Bash) and Google's
  [Android platform-tools](https://developer.android.com/tools/releases/platform-tools) (for `adb`).
- The [Shramko Goggles Link](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/) installer for Windows, kept in
  your Downloads folder (1.6.6 to 1.7.0; tested with 1.6.6). It is only used to switch on service mode. The script
  runs it only if its SHA-256 is one it knows.
- An analog drone camera and video transmitter, and its frequency in MHz.

## Run it

**Close DJI Assistant 2 first, and never start analog while the goggles are updating firmware.** Shramko Goggles
Link, which these programs run, closes DJI Assistant 2 by force; that can cut an update off.

1. Download `analog-v0.4.1-alpha.zip` from
   [the release](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.4.1-alpha), check the
   SHA-256 shown there, unzip it. Open Git Bash in the folder `analog-v0.4.1-alpha/v0.4`.
2. If `adb` is not on your PATH, tell the script where it is:
   `export ANALOG_ADB=/c/platform-tools/adb.exe`
3. Switch the goggles on, connect them to the PC, wait for the DJI screen. Switch the drone on.
4. Start, with your frequency:

   ```bash
   bash analog_v04.sh start --accept-risk --freq 5658 --seconds 600
   ```

   Without `--accept-risk` it prints the risk notice and does nothing. `--seconds` is how long the picture runs
   (default 60, at most 3600). The first minute or two is preparation.
5. Look into the goggles. **Do not double-tap them while analog runs** (it can crash DJI's media service).
6. It stops and restores the goggles by itself when the time is up. Ctrl+C in the same window stops it earlier. The
   line `RESTORED` means DJI's radio firmware and screen are back.
7. Switch the goggles off and on before you use them with a DJI drone.

Common race-band frequencies: R1 5658, R2 5695, R3 5732, R4 5769, R5 5806, R6 5843, R7 5880, R8 5917. F4 is 5800.

The script exits with 0 after `RESTORED`, with 5 if the restore failed, and with another code when it refused to
start. Changed since 0.4.0: these exit codes, and the files may be replaced while it runs without breaking the run.

## If something goes wrong

- **Nothing it changes survives a power-off.** If in doubt, switch the goggles off and on.
- The window was closed in the middle: run `bash analog_v04.sh stop`. If it says another session holds a lock and
  none runs, delete the folder it names and run `stop` again.
- "video plane: DJI still feeds it": if the goggles show their camera view, double-tap once; if they show a blue live
  view, switch them off and on, then start again.
- `REFUSED:` means it stopped before going further; the line says why.
- Tell me what you saw: open an [issue](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues) and attach
  `summary.txt` from the output folder the script names (look through it and remove anything personal first).

DJI is a trademark of its owner. This project is independent and unofficial and is not affiliated with, authorized or
endorsed by DJI.
