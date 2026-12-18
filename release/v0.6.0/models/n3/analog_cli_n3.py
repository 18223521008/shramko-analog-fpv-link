#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli_n3.py - Shramko Analog FPV Link v0.6.0-alpha, DJI Goggles N3 module (firmware 01.00.0900).

Analog 5.8 GHz in the N3's own radio. Permanent mode is the default: install writes a 14-byte boot hook into the
goggles' OWN /vendor/lib64/gps.default.so so Analog survives a reboot, and remove restores the exact stock file
(SHA-256 verified). A volatile Try (RAM only) is also available for a one-off test without any /vendor write.

This is the entry the Shramko Goggles Link dispatcher runs for the N3 (docs/goggles-link-contract.md, protocol
menu-cli/1). The dispatcher calls it as  models/n3/analog_cli_n3.py <verb> [options]  with ANALOG_LOCK_HELD=1 and
reads the same JSON object the Goggles 3 entry prints (it also carries `message` and `model` for the dispatcher).

    python analog_cli_n3.py status [--json]                read-only: what of ours is on the N3, and if it is ready
    python analog_cli_n3.py install --accept-risk [--json] Permanent: boot hook in /vendor, survives reboot
    python analog_cli_n3.py remove  --accept-risk [--json] restore 100% stock (SHA-256 verified) and delete ours
    python analog_cli_n3.py boot-off --accept-risk         keep the install but do not start Analog at power-on
    python analog_cli_n3.py boot-on  --accept-risk         start Analog at power-on again
    python analog_cli_n3.py try --accept-risk [--json]     Temporary (RAM): ANALOG until the goggles are switched off
    python analog_cli_n3.py end --accept-risk [--json]     stop the Temporary now and revert the radio to stock

Permanent mode (analog-n3, GPL-3.0-or-later): install backs up the goggles' own stock gps.default.so to
/vendor/odji/gps.default.so.stock and to --out (SHA-256 recorded), then replaces it with the owner-built patched
copy and pushes /vendor/b.so + /vendor/odji_boot.sh + the /vendor/odji payload. remove restores that exact stock
file and verifies the SHA-256, then deletes everything of ours. The patched gps.default.so and b.so are built by
the owner from their OWN goggles' files (source/boot/patch_gps_hook.py, source/build.sh); DJI's binary is never
shipped. The verbs it writes with always refuse unless --accept-risk is given. result['writes'] and README list
every path touched. Recovery if the goggles will not boot after a change: reflash stock firmware with DJI
Assistant 2 (DJI removes old versions from the list, so a backup is kept on the device and under --out).

Entry onto the N3: the N3's adb is not root by default. v0.6.0 brings NO new exploit. It uses a root adb that is
already open on firmware 01.00.0900 (opened by the owner, e.g. with Shramko Goggles Link's experimental N3 path).
When adb does not see a rooted N3 on 01.00.0900, every verb refuses and writes nothing.

NOT VERIFIED ON N3 HARDWARE by us. There is no N3 on the maintainer's bench. The Permanent mechanism is verified
by the analog-n3 owners on 01.00.0900; we have not run it live. The on-goggles binaries are built from source/ by
source/build.sh and are not committed; owners verify on real hardware (issue #73). When the built payload (bin/)
is absent, the writing verbs refuse with payload_not_built and change nothing.

Options: --adb PATH (default: adb on PATH, or $ANALOG_ADB), --out DIR (run folder), --lock DIR (ignored when
ANALOG_LOCK_HELD=1, i.e. the dispatcher already holds the goggles lock), --serial SERIAL, --expect-device SERIAL,
--expect-incremental N (firmware build; refuse before any change when the one adb device is another one), --label
TEXT, --no-service-mode (accepted for contract parity), --ggl-setup PATH (accepted and ignored on the N3). Unknown
options are accepted and ignored (contract forward-compatibility). With --json the last line of standard output is
one JSON object (contract menu-cli/1); the log goes to standard error. Exit codes: 0 done, 1 failed, 2 the risk
was not accepted, 3 refused (nothing was changed), 64 wrong arguments.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

VERSION = 'v0.6.0-alpha'
PROTOCOL = 'menu-cli/1'
MODEL = 'DJI Goggles N3'
# How the N3 names itself. The dispatcher routes by ro.build.product; we also accept ro.product.device.
PRODUCT_BUILD = 'e3t_zv300'
PRODUCT_DEVICE = 'zv300'
FIRMWARE_WANT = '01.00.0900'          # the only firmware the experimental N3 work is built and tested on (issue #7)
FEATURES = []                          # the N3 module offers nothing beyond base menu-cli/1 that a program relies on
HERE = Path(__file__).resolve().parent
BIN_DIR = HERE / 'bin'                 # built payload (source/build.sh writes here); not committed in v0.6.0
ISSUE_N3 = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/73'
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57'

# The RAM Try payload: file in bin/ -> (destination on the goggles, make executable). Mirrors source/sdr/
# odji_analog_start.sh exactly (zero /vendor or /system writes). The mod .so set is pushed into odji/mods/.
PAYLOAD_BINS = (
    ('s2_usb3_ctl', '/data/local/tmp/s2_usb3_ctl', True),
    ('s2_sdr_daemon', '/data/local/tmp/s2_sdr_daemon', True),
    ('die_probe', '/data/local/tmp/die_probe', True),
    ('s2_rf_switch.sh', '/data/local/tmp/odji/s2_rf_switch.sh', True),
    ('s2_ap_hook_g3.bin', '/data/local/tmp/odji/s2_ap_hook_g3.bin', False),
    ('s2_ap_hook.bin', '/data/local/tmp/odji/s2_ap_hook.bin', False),
    ('libodji_loader.so', '/data/local/tmp/odji/libodji_loader.so', False),
)
PAYLOAD_MODS = (
    'mod_display_hook.so', 'mod_input_guard.so', 'mod_switch_aircraft.so', 'mod_analog_menu.so',
    'mod_sdr_view.so', 'mod_sounds.so', 'mod_background.so', 'mod_cal_hide.so',
)
PAYLOAD_MOD_N3 = 'mod_menu_inject.so'          # N3-only: uses 01.00.0900 libew_gls offsets
# The LD_PRELOAD the volatile dji_glasses runs with (same order as odji_analog_start.sh).
PRELOAD = (':'.join('/data/local/tmp/odji/mods/' + m for m in
                    ('mod_display_hook.so', 'mod_input_guard.so', 'mod_sounds.so', 'mod_background.so'))
           + ':/data/local/tmp/odji/libodji_loader.so')

# --- Permanent mode (survives reboot). Mechanism from analog-n3 (GPL-3.0-or-later, source/boot/): a 14-byte
# --- DT_SONAME -> DT_NEEDED "/vendor/b.so" edit of the goggles' OWN /vendor/lib64/gps.default.so, so dji_sys
# --- loads b.so at boot, which runs /vendor/odji_boot.sh. Only the known N3 fw 01.00.0900 stock file is ever
# --- touched; its stock bytes are backed up (device + PC) with SHA-256, and remove restores them, SHA-256
# --- verified. gps.default.so is DJI's binary: the owner patches their OWN copy (patch_gps_hook.py); we never
# --- ship DJI's file.
GPS_PATH = '/vendor/lib64/gps.default.so'
GPS_STOCK_MD5 = '3d16501de7a4ed0d7232eb4611dccd03'      # N3 fw 01.00.0900 build 29024 stock (patch_gps_hook.py)
GPS_PATCHED_MD5 = '18512db0aee96d3ad6d94292423e35f3'     # the same file after the 14-byte /vendor/b.so hook
VENDOR_ODJI = '/vendor/odji'
VENDOR_BSO = '/vendor/b.so'
VENDOR_BOOT = '/vendor/odji_boot.sh'
STOCK_BAK = '/vendor/odji/gps.default.so.stock'
STATE_DIR = '/data/local/tmp/odji'
DISABLED = '/data/local/tmp/odji/DISABLED'
# What a Permanent install writes to the goggles (result['writes'] and README). gps.default.so is the only
# modified stock file; everything else is ours and remove deletes it.
PERM_WRITES = (
    '/vendor/lib64/gps.default.so  (14 bytes changed; stock backed up with SHA-256 to %s and to --out/backup)' % STOCK_BAK,
    '/vendor/b.so  (new: boot trigger, built from source/boot/n3_boot.c)',
    '/vendor/odji_boot.sh  (new: boot launcher, source/boot/odji_boot.sh)',
    '/vendor/odji/  (new: s2_sdr_daemon, s2_usb3_ctl, die_probe, s2_rf_switch.sh, mods/, VERSION, gps.default.so.stock)',
    '/data/local/tmp/odji/  (runtime state: .boot_id, DISABLED kill-switch, logs)',
)
# Permanent payload built into bin/ by the owner (source/build.sh + source/boot). b.so and the patched
# gps.default.so are built from the owner's OWN goggles' stock file and are never shipped in the repo.
PERM_BINS_BUILT = ('b.so', 'gps.default.so.patched')

VERBS_REFUSED = {
    'usb-off': "The N3 module does not change the goggles' USB mode in v0.6.0.",
    'usb-on': "The N3 module does not change the goggles' USB mode in v0.6.0.",
    'pause': 'pause is not implemented for the N3 in v0.6.0. Use end to stop a Try, or boot-off to stop the '
             'Permanent install starting at boot.',
    'resume': 'resume is not implemented for the N3 in v0.6.0. Use try to start a RAM session, or boot-on.',
}
ALL_VERBS = ['status', 'install', 'remove', 'boot-off', 'boot-on', 'try', 'end'] + sorted(VERBS_REFUSED)

SERIAL_RE = re.compile(r'[A-Za-z0-9._:][A-Za-z0-9._:-]{0,63}')     # an adb serial we pass on; never starts with '-'
INCREMENTAL_RE = re.compile(r'[0-9]{1,12}')
CODE_SUFFIXES = {'.py', '.pyc', '.pyo', '.pyd', '.pth', '.dll', '.so', '.exe', '.ps1', '.cmd', '.bat'}


class Refused(Exception):
    """Stopped before anything on the goggles was changed. `code` is the contract machine word."""

    def __init__(self, text, code='refused', reason=None):
        super().__init__(text)
        self.code = code
        self.reason = reason            # the N3 machine word for the extra `n3` field


class Run:
    def __init__(self, as_json, out_dir):
        self.as_json, self.dir = as_json, out_dir
        self.stream = sys.stderr if as_json else sys.stdout

    def say(self, text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        print(line, file=self.stream, flush=True)
        if self.dir:
            with open(self.dir / 'timeline.txt', 'a', encoding='utf-8') as f:
                f.write(line + '\n')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def check_sums(folder):
    """Every file listed in folder/SHA256SUMS.txt has that SHA-256. Returns the names that differ or are missing."""
    bad = []
    sums = folder / 'SHA256SUMS.txt'
    if not sums.is_file():
        return ['SHA256SUMS.txt']
    for line in sums.read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        name = parts[1].lstrip('*')
        p = folder / name
        if '..' in Path(name).parts or not p.is_file() or sha256_file(p) != parts[0].lower():
            bad.append(name)
    return bad


def unlisted_code(folder):
    """Files on the PC side that Python could import or that could be dropped next to ours to hijack a run, that
    SHA256SUMS.txt does not list. runs/ holds only our own logs; bin/ is the device payload built by
    source/build.sh (pushed to the goggles, never imported here), so neither is a PC-side code surface."""
    sums = folder / 'SHA256SUMS.txt'
    listed = {ln.split()[1].lstrip('*') for ln in sums.read_text(encoding='utf-8').splitlines()
              if len(ln.split()) == 2} if sums.is_file() else set()
    out = []
    for p in folder.rglob('*'):
        rel = p.relative_to(folder).as_posix()
        parts = rel.split('/')
        if (p.suffix.lower() in CODE_SUFFIXES and parts[0] not in ('runs', 'bin') and '__pycache__' not in parts
                and rel not in listed and p.is_file()):
            out.append(rel)
    return sorted(out)


def adb_cmd(adb, *args, timeout=120):
    try:
        r = subprocess.run([adb, *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '').replace('\r', ''), (r.stderr or '').replace('\r', '')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, '', str(e)


def adb_devices(adb):
    rc, out, _ = adb_cmd(adb, 'devices')
    if rc != 0:
        return None
    return [ln.split('\t')[0] for ln in out.splitlines()[1:] if ln.endswith('\tdevice')]


def sh(adb, serial, cmd, timeout=120):
    """One adb shell command on the chosen device. 'ulimit -c 0;' first, as the skill's hardware rules require."""
    return adb_cmd(adb, '-s', serial, 'shell', 'ulimit -c 0; ' + cmd, timeout=timeout)


def norm_fw(fw):
    """A firmware string reduced to digits so 01.00.0900 and 01.00.09.00 compare equal (as n3_firmware._norm)."""
    keep = ''.join(c for c in str(fw or '') if c.isdigit())
    return keep.lstrip('0') or '0'


def read_firmware(adb, serial):
    """The N3 firmware string from getprop: a [*version*]: [NN.NN.NNNN] line (same scan as Goggles Link's N3
    report). Returns the NN.NN.NNNN string or '' when none is found."""
    rc, out, _ = sh(adb, serial, 'getprop')
    if rc != 0:
        return ''
    for ln in out.splitlines():
        m = re.match(r'\s*\[([^\]]*)\]:\s*\[([^\]]*)\]', ln)
        if m and 'version' in m.group(1) and re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', m.group(2).strip()):
            return m.group(2).strip()
    return ''


def is_root(adb, serial):
    """True when the adb shell is uid 0 (the root adb the N3 needs). Reads `id`, as Goggles Link's N3 report."""
    rc, out, _ = sh(adb, serial, 'id')
    if rc != 0:
        return False
    m = re.search(r'\buid=(\d+)', out)
    return bool(m and m.group(1) == '0')


def payload_ready():
    """The names missing from bin/ for a RAM Try, or [] when the whole RAM payload is built and present."""
    if not BIN_DIR.is_dir():
        return ['bin/ (run source/build.sh)']
    miss = [n for n, _dest, _x in PAYLOAD_BINS if not (BIN_DIR / n).is_file()]
    miss += ['mods/' + m for m in PAYLOAD_MODS if not (BIN_DIR / 'mods' / m).is_file()]
    return miss


def perm_payload_ready():
    """The names missing for a Permanent install, or [] when everything is present. Adds the boot trigger and the
    owner-built patched gps.default.so to the shared RAM payload; the boot launcher ships as source."""
    miss = payload_ready()
    if BIN_DIR.is_dir():
        miss += [n for n in PERM_BINS_BUILT if not (BIN_DIR / n).is_file()]
    if not (HERE / 'source' / 'boot' / 'odji_boot.sh').is_file():
        miss.append('source/boot/odji_boot.sh')
    return miss


def md5_on(adb, serial, path):
    """md5 of a file on the goggles via md5sum, or None if it is absent/unreadable."""
    rc, out, _ = sh(adb, serial, 'md5sum %s 2>/dev/null' % path)
    m = re.match(r'([0-9a-fA-F]{32})', out.strip())
    return m.group(1).lower() if (rc == 0 and m) else None


def path_exists(adb, serial, path):
    rc, out, _ = sh(adb, serial, '[ -e %s ] && echo __Y__ || echo __N__' % path)
    return rc == 0 and '__Y__' in out


def read_state(adb, serial):
    """Read-only picture of what of ours is on the N3: Permanent install (ours gps hook + /vendor/odji), whether
    boot is disabled, and whether the volatile RAM daemon is running."""
    gps = md5_on(adb, serial, GPS_PATH)
    vendor = path_exists(adb, serial, VENDOR_ODJI)
    disabled = path_exists(adb, serial, DISABLED)
    rc, out, _ = sh(adb, serial, "ps -A 2>/dev/null | grep -E '[s]2_sdr_daemon' || true")
    running = bool(out.strip()) if rc == 0 else False
    ours = (gps == GPS_PATCHED_MD5) and vendor
    if ours:
        state = 'installed_boot_off' if disabled else 'installed'
    elif running:
        state = 'temporary_until_power_off'
    else:
        state = 'not_installed'
    return {'state': state, 'gps_md5': gps, 'ours': ours, 'vendor_present': vendor, 'disabled': disabled,
            'running': running, 'session': {'running': running, 'healthy': running,
                                            'mode': 'start' if running else None}}


def device_state(adb, serial):
    """Back-compat (state, session) pair for the RAM try/end paths."""
    st = read_state(adb, serial)
    return st['state'], st['session']


def deploy_and_start(run, adb, serial, out_dir):
    """Push the RAM payload to /data/local/tmp/odji/ and start the volatile daemon + UI. Everything is RAM only."""
    run.say('[1/4] deploying volatile SDR engine to /data/local/tmp/odji/ (zero /vendor or /system writes)')
    sh(adb, serial, 'mkdir -p /data/local/tmp/odji/mods /data/local/tmp/odji/themes /data/local/tmp/odji/bg')
    for name, dest, make_x in PAYLOAD_BINS:
        src = BIN_DIR / name
        rc, _o, err = adb_cmd(adb, '-s', serial, 'push', str(src), dest)
        if rc != 0:
            raise Refused('adb push failed for %s: %s' % (name, (err or '').strip()[:120]), code='failed')
    for m in PAYLOAD_MODS:
        adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / 'mods' / m), '/data/local/tmp/odji/mods/' + m)
    n3mod = BIN_DIR / 'mods' / PAYLOAD_MOD_N3
    if n3mod.is_file():
        adb_cmd(adb, '-s', serial, 'push', str(n3mod), '/data/local/tmp/odji/mods/' + PAYLOAD_MOD_N3)
        sh(adb, serial, 'touch /data/local/tmp/odji/menu-inject-on')
    else:
        sh(adb, serial, 'rm -f /data/local/tmp/odji/mods/%s /data/local/tmp/odji/menu-inject-on' % PAYLOAD_MOD_N3)
    sh(adb, serial, 'chmod +x /data/local/tmp/s2_usb3_ctl /data/local/tmp/die_probe '
                    '/data/local/tmp/s2_sdr_daemon /data/local/tmp/odji/s2_rf_switch.sh')
    run.say('[2/4] starting standalone s2_sdr_daemon (RAM)')
    sh(adb, serial,
       "pkill -x s2_sdr_daemon 2>/dev/null || killall s2_sdr_daemon 2>/dev/null || true; "
       "rm -f /data/local/tmp/odji/DISABLED /data/local/tmp/o/rfpu; mkdir -p /data/local/tmp/o; "
       "chmod 777 /data/local/tmp/o; sleep 0.2; "
       "nohup /data/local/tmp/s2_sdr_daemon --daemon >/data/local/tmp/odji/sdr-daemon.log 2>&1 </dev/null &")
    run.say('[3/4] reloading dji_glasses with the volatile Analog Source overlay')
    sh(adb, serial,
       "setprop dji.glasses_service 0; sleep 0.6; pkill -x dji_glasses 2>/dev/null || true; sleep 0.4; "
       "LD_PRELOAD=%s ODJI_MODS_DIR=/data/local/tmp/odji/mods ODJI_STATE_DIR=/data/local/tmp/odji "
       "nohup /system/bin/dji_glasses -g -f >/data/local/tmp/odji/ui.log 2>&1 </dev/null &" % PRELOAD)
    time.sleep(2)
    run.say('[4/4] started; the overlay appears under Switch Aircraft -> Analog FPV')
    if out_dir:
        rc, log, _ = sh(adb, serial, 'cat /data/local/tmp/odji/sdr-daemon.log 2>/dev/null || true')
        (out_dir / 'sdr-daemon.log').write_text(log, encoding='utf-8')


def stop_session(run, adb, serial):
    """End a Temporary now: stop the daemon, revert the Sparrow2 radio to stock DJI O4, restore the stock UI.
    Mirrors source/sdr/odji_analog_start.sh --stop; harmless when nothing of ours is running."""
    run.say('[1/3] stopping s2_sdr_daemon and clearing volatile state')
    sh(adb, serial, "pkill -x s2_sdr_daemon 2>/dev/null || killall s2_sdr_daemon 2>/dev/null || true; "
                    "rm -f /data/local/tmp/odji/analog-on /data/local/tmp/o/canvas /data/local/tmp/o/rfpu")
    run.say('[2/3] reverting Sparrow2 to stock DJI O4 digital RF')
    sh(adb, serial,
       'if [ -x /data/local/tmp/odji/s2_rf_switch.sh ]; then /system/bin/sh /data/local/tmp/odji/s2_rf_switch.sh '
       'revert; else setprop dji.sdrs_agent_service 0; sleep 0.3; setprop dji.sdrs_agent_service 1; fi')
    run.say('[3/3] restoring the stock dji_glasses UI')
    sh(adb, serial, "pkill -x dji_glasses 2>/dev/null || true; setprop dji.glasses_service 0; sleep 0.5; "
                    "setprop dji.glasses_service 1")


def backup_stock_gps(run, adb, serial, out_dir):
    """Back up the goggles' own stock gps.default.so to --out/backup and to the device, recording its SHA-256.
    Returns (sha256, md5). Raises Refused when the file is not the known N3 0900 stock (nothing is touched)."""
    md5 = md5_on(adb, serial, GPS_PATH)
    if md5 != GPS_STOCK_MD5:
        raise Refused('the N3 %s is md5 %s, not the known stock %s for firmware %s: not touching it. If this is a '
                      'different build, report it (%s) so the Permanent hook can be mapped for it.'
                      % (GPS_PATH, md5 or 'unreadable', GPS_STOCK_MD5, FIRMWARE_WANT, ISSUE_N3), reason='unknown_gps')
    bdir = out_dir / 'backup'
    bdir.mkdir(parents=True, exist_ok=True)
    local = bdir / 'gps.default.so.stock'
    rc, _o, err = adb_cmd(adb, '-s', serial, 'pull', GPS_PATH, str(local))
    if rc != 0 or not local.is_file():
        raise Refused('could not back up %s from the goggles (%s): nothing was changed'
                      % (GPS_PATH, (err or '').strip()[:100]), code='failed')
    sha = sha256_file(local)
    (bdir / 'manifest.json').write_text(json.dumps(
        {'path': GPS_PATH, 'md5': md5, 'sha256': sha, 'firmware': FIRMWARE_WANT,
         'when': time.strftime('%Y-%m-%dT%H:%M:%S')}, indent=1) + '\n', encoding='utf-8')
    sh(adb, serial, 'mount -o remount,rw /vendor 2>/dev/null; mkdir -p %s' % VENDOR_ODJI)
    adb_cmd(adb, '-s', serial, 'push', str(local), STOCK_BAK)
    run.say('backed up stock %s (sha256 %s..., md5 %s) to %s and %s' % (GPS_PATH, sha[:12], md5, STOCK_BAK, local))
    return sha, md5


def perm_install(run, adb, serial):
    """Push the permanent payload to /vendor/odji, the boot trigger to /vendor/b.so and /vendor/odji_boot.sh, and
    replace /vendor/lib64/gps.default.so with the owner-built patched copy. backup_stock_gps ran first."""
    run.say('[1/4] remounting /vendor read-write and creating %s' % VENDOR_ODJI)
    sh(adb, serial, 'mount -o remount,rw /vendor 2>/dev/null; mkdir -p %s/mods %s/themes %s/bg %s'
       % (VENDOR_ODJI, VENDOR_ODJI, VENDOR_ODJI, STATE_DIR))
    run.say('[2/4] pushing the permanent payload to %s' % VENDOR_ODJI)
    for name, dest in (('s2_usb3_ctl', VENDOR_ODJI + '/s2_usb3_ctl'),
                       ('s2_sdr_daemon', VENDOR_ODJI + '/s2_sdr_daemon'),
                       ('die_probe', VENDOR_ODJI + '/die_probe'),
                       ('s2_rf_switch.sh', VENDOR_ODJI + '/s2_rf_switch.sh'),
                       ('b.so', VENDOR_BSO)):
        rc, _o, err = adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / name), dest)
        if rc != 0:
            raise Refused('adb push failed for %s: %s. The stock %s is still intact; run remove.'
                          % (name, (err or '').strip()[:80], GPS_PATH), code='failed')
    for m in PAYLOAD_MODS:
        adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / 'mods' / m), VENDOR_ODJI + '/mods/' + m)
    adb_cmd(adb, '-s', serial, 'push', str(HERE / 'source' / 'boot' / 'odji_boot.sh'), VENDOR_BOOT)
    sh(adb, serial, 'echo %s > %s/VERSION; chmod 755 %s %s %s/s2_sdr_daemon %s/s2_usb3_ctl %s/die_probe '
                    '%s/s2_rf_switch.sh 2>/dev/null || true'
       % (VERSION, VENDOR_ODJI, VENDOR_BOOT, VENDOR_BSO, VENDOR_ODJI, VENDOR_ODJI, VENDOR_ODJI, VENDOR_ODJI))
    run.say('[3/4] installing the 14-byte boot hook into %s (stock already backed up)' % GPS_PATH)
    rc, _o, err = adb_cmd(adb, '-s', serial, 'push', str(BIN_DIR / 'gps.default.so.patched'), GPS_PATH)
    if rc != 0:
        raise Refused('could not write the patched %s: %s. The stock copy is safe at %s and under --out/backup; '
                      'run remove to be sure.' % (GPS_PATH, (err or '').strip()[:80], STOCK_BAK), code='failed')
    sh(adb, serial, 'chmod 644 %s; chcon u:object_r:vendor_file:s0 %s 2>/dev/null || true; sync; '
                    'rm -f %s; mount -o remount,ro /vendor 2>/dev/null' % (GPS_PATH, GPS_PATH, DISABLED))
    run.say('[4/4] installed; Permanent Analog starts at the next boot')


def perm_remove(run, adb, serial, out_dir):
    """Restore the exact stock gps.default.so (SHA-256 verified) and delete everything of ours. Returns
    (ok, expect_sha, now_sha, now_md5). Raises Refused/failed when no trustworthy backup is present."""
    run.say('[1/4] locating and verifying the stock backup on the goggles')
    if not path_exists(adb, serial, STOCK_BAK):
        raise Refused('no stock gps.default.so backup on the goggles (%s) to restore from. If you have the PC '
                      'backup from install (under --out/backup), push it to %s and run remove again, or reflash '
                      'stock firmware with DJI Assistant 2.' % (STOCK_BAK, STOCK_BAK), code='failed')
    bak_md5 = md5_on(adb, serial, STOCK_BAK)
    if bak_md5 != GPS_STOCK_MD5:
        raise Refused('the on-device backup %s is not the known stock (md5 %s): not restoring a wrong file. '
                      'Reflash stock firmware with DJI Assistant 2.' % (STOCK_BAK, bak_md5 or 'unreadable'),
                      code='failed')
    rdir = out_dir / 'restore'
    rdir.mkdir(parents=True, exist_ok=True)
    pulled = rdir / 'gps.default.so.stock'
    rc, _o, _e = adb_cmd(adb, '-s', serial, 'pull', STOCK_BAK, str(pulled))
    if rc != 0 or not pulled.is_file():
        raise Refused('could not read the on-device backup %s to verify it; nothing was changed' % STOCK_BAK,
                      code='failed')
    expect_sha = sha256_file(pulled)
    run.say('[2/4] stopping analog and restoring %s from the verified backup' % GPS_PATH)
    sh(adb, serial, 'pkill -x s2_sdr_daemon 2>/dev/null || true; sleep 1')
    sh(adb, serial, 'mount -o remount,rw /vendor 2>/dev/null; cp %s %s.restore; chmod 644 %s.restore; '
                    'chcon u:object_r:vendor_file:s0 %s.restore 2>/dev/null || true; sync; mv -f %s.restore %s; sync'
       % (STOCK_BAK, GPS_PATH, GPS_PATH, GPS_PATH, GPS_PATH, GPS_PATH))
    run.say('[3/4] deleting /vendor/b.so, /vendor/odji_boot.sh, /vendor/odji and /data/local/tmp/odji')
    sh(adb, serial, 'rm -f %s %s; rm -rf %s; rm -rf %s; sync; mount -o remount,ro /vendor 2>/dev/null'
       % (VENDOR_BSO, VENDOR_BOOT, VENDOR_ODJI, STATE_DIR))
    run.say('[4/4] verifying the restore by SHA-256')
    after = rdir / 'gps.default.so.after'
    rc, _o, _e = adb_cmd(adb, '-s', serial, 'pull', GPS_PATH, str(after))
    now_sha = sha256_file(after) if after.is_file() else None
    now_md5 = md5_on(adb, serial, GPS_PATH)
    ok = (now_md5 == GPS_STOCK_MD5) and (now_sha == expect_sha)
    return ok, expect_sha, now_sha, now_md5


def set_boot(run, adb, serial, enabled):
    """boot-on (enabled=True) removes the DISABLED kill-switch; boot-off creates it. The install stays in place."""
    if enabled:
        run.say('removing the boot kill-switch %s' % DISABLED)
        sh(adb, serial, 'rm -f %s' % DISABLED)
    else:
        run.say('creating the boot kill-switch %s (install stays, Analog will not start at boot)' % DISABLED)
        sh(adb, serial, 'mkdir -p %s; touch %s' % (STATE_DIR, DISABLED))


def take_lock(lock):
    try:
        lock.mkdir(parents=False)
    except FileExistsError:
        try:
            owner = (lock / 'owner').read_text(encoding='utf-8', errors='replace')[:90].strip()
        except OSError:
            owner = '?'
        raise Refused('another analog session holds %s (%s); if none runs, delete that folder' % (lock, owner),
                      code='busy')
    (lock / 'owner').write_text('analog-n3 %s, pid %d, %s\n'
                                % (VERSION, os.getpid(), time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog='analog_cli_n3.py', description=__doc__.split('\n')[0])
    ap.add_argument('verb', choices=ALL_VERBS)
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or 'adb')
    ap.add_argument('--ggl-setup', default=os.environ.get('ANALOG_GGL_SETUP'))   # accepted, ignored on the N3
    ap.add_argument('--out')
    ap.add_argument('--lock', default=os.environ.get('ANALOG_LOCK') or
                    os.path.join(os.environ.get('TMP') or os.environ.get('TEMP') or '/tmp',
                                 'shramko-analog-goggles.lock'))
    ap.add_argument('--serial')
    ap.add_argument('--expect-device')
    ap.add_argument('--expect-incremental')
    ap.add_argument('--label', default='')
    ap.add_argument('--no-service-mode', action='store_true')
    try:
        a, _unknown = ap.parse_known_args(argv)        # unknown contract options are accepted and ignored
    except SystemExit as e:
        return 64 if e.code else 0
    if a.label and not re.fullmatch(r'[A-Za-z0-9._-]{1,40}', a.label):
        print('--label: 1 to 40 of A-Z a-z 0-9 . _ -', file=sys.stderr)
        return 64
    for name in ('serial', 'expect_device'):
        v = getattr(a, name)
        if v is not None and not SERIAL_RE.fullmatch(v):
            print('--%s: 1 to 64 of A-Z a-z 0-9 . _ : -, not starting with -' % name.replace('_', '-'),
                  file=sys.stderr)
            return 64
    if a.expect_incremental is not None and not INCREMENTAL_RE.fullmatch(a.expect_incremental):
        print('--expect-incremental: 1 to 12 digits', file=sys.stderr)
        return 64

    verb = a.verb
    result = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': verb, 'ok': False, 'code': 'failed',
              'text': '', 'message': '', 'model': None, 'state': None, 'run_dir': None, 'result': None,
              'tinkerglass_usb': None, 'stock_now': None, 'needs_power_cycle': None, 'needs_reboot': None,
              'firmware': None, 'pinned_bundle': None, 'label': a.label or None, 'ours': None, 'ours_reason': None,
              'session': None, 'was_running': None, 'mode_kept': None, 'writes': None, 'backup': None,
              'features': list(FEATURES),
              'n3': {'model': MODEL, 'ready': False, 'reason': None, 'firmware_want': FIRMWARE_WANT}}

    def finish(rc):
        result['message'] = result['text']        # the dispatcher reads `message`; `text` is the G3 contract field
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        if a.json:
            print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
        else:
            print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
        return rc

    run = Run(a.json, None)

    if verb in VERBS_REFUSED:
        result.update(code='refused', text=VERBS_REFUSED[verb])
        result['n3']['reason'] = 'verb_not_in_n3_v0_6_0'
        return finish(3)
    if verb != 'status' and not a.accept_risk:
        result.update(code='needs_risk', text='%s changes the goggles: read README.md, then add --accept-risk' % verb)
        return finish(2)

    out_dir = Path(a.out) if a.out else HERE / 'runs' / ('%s-%s%s' % (time.strftime('%Y%m%d-%H%M%S'), verb,
                                                                       '-' + a.label if a.label else ''))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        run.dir = out_dir
        result['run_dir'] = str(out_dir)
    except OSError as e:
        result.update(text='cannot create the run folder %s (%s)' % (out_dir, e))
        return finish(1)

    # The dispatcher already holds the goggles lock (C:/dev/.goggles-lock) and sets ANALOG_LOCK_HELD=1; do not
    # take our own lock then (one USB owner). Standalone, we take it ourselves.
    lock_held = os.environ.get('ANALOG_LOCK_HELD') == '1'
    lock = Path(a.lock)
    have_lock = False
    try:
        bad = check_sums(HERE) + ['%s (not in SHA256SUMS.txt)' % n for n in unlisted_code(HERE)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        if not lock_held:
            take_lock(lock)
            have_lock = True
        run.say('Shramko Analog FPV Link %s, N3 module: %s (run folder %s)' % (VERSION, verb, out_dir))

        # --- find and identify the N3 ---
        devs = adb_devices(a.adb)
        if devs is None:
            raise Refused('adb does not run (%s): install Android platform-tools or pass --adb' % a.adb)
        if not devs:
            raise Refused('adb sees no device: open a root adb on the N3 (firmware %s) first; nothing was started. '
                          'v0.6.0 brings no new exploit for the N3.' % FIRMWARE_WANT,
                          code='needs_service_mode', reason='no_device')
        if len(devs) != 1:
            raise Refused('more than one adb device: leave only the DJI Goggles N3 connected',
                          reason='more_than_one_device')
        serial = devs[0]
        if not SERIAL_RE.fullmatch(serial):
            raise Refused('the adb device has a serial this program does not pass on: %r' % serial[:64],
                          code='not_goggles3', reason='not_n3')
        if a.serial and serial != a.serial:
            raise Refused('the adb device is %s, not %s' % (serial, a.serial), code='wrong_device')
        if a.expect_device and serial != a.expect_device:
            raise Refused('the adb device is %s, not the expected %s: nothing was changed' % (serial, a.expect_device),
                          code='wrong_device')
        rc, prod_build, _ = sh(a.adb, serial, 'getprop ro.build.product')
        rc2, prod_dev, _ = sh(a.adb, serial, 'getprop ro.product.device')
        pb, pd = prod_build.strip(), prod_dev.strip()
        if PRODUCT_BUILD not in pb and PRODUCT_DEVICE not in pd:
            raise Refused('the adb device is not a DJI Goggles N3 (ro.build.product=%r, ro.product.device=%r)'
                          % (pb[:40], pd[:40]), code='not_goggles3', reason='not_n3')
        result['model'] = pb or pd or PRODUCT_BUILD
        fw = read_firmware(a.adb, serial)
        result['firmware'] = fw or None
        if a.expect_incremental and norm_fw(fw) != norm_fw(a.expect_incremental):
            raise Refused('the goggles firmware is %s, not the expected build %s: nothing was changed'
                          % (fw or '?', a.expect_incremental), code='wrong_device')
        if norm_fw(fw) != norm_fw(FIRMWARE_WANT):
            raise Refused('the N3 firmware is %s, but the experimental N3 work is only for %s: nothing was changed'
                          % (fw or 'unknown', FIRMWARE_WANT), reason='wrong_firmware')
        # root adb is the entry; nothing of ours is written without it
        if not is_root(a.adb, serial):
            raise Refused('needs root ADB on %s: the N3 adb shell is not uid 0. Open a root adb first (v0.6.0 brings '
                          'no new exploit); nothing was written.' % FIRMWARE_WANT, reason='needs_root_adb')

        result['n3'].update(product=pb or pd)
        st = read_state(a.adb, serial)
        result.update(state=st['state'], session=st['session'], ours=st['ours'],
                      stock_now=(st['state'] == 'not_installed'),
                      needs_power_cycle=(st['state'] == 'temporary_until_power_off'))

        # --- status: read-only ---
        if verb == 'status':
            ram_miss = payload_ready()
            perm_miss = perm_payload_ready()
            ram_ready, perm_ready = not ram_miss, not perm_miss
            result['writes'] = list(PERM_WRITES)
            result['n3'].update(ready=ram_ready, reason='ok' if ram_ready else 'payload_not_built',
                                perm_ready=perm_ready, payload_missing=(perm_miss or ram_miss)[:12])
            result.update(ok=True, code='done')
            if st['state'] == 'installed':
                result['text'] = ('Permanent Analog is installed on the N3 and starts at power-on. Open Switch '
                                  'Aircraft -> Analog FPV. Run remove to restore 100%% stock (SHA-256 verified).')
            elif st['state'] == 'installed_boot_off':
                result['text'] = ('Permanent Analog is installed but set NOT to start at boot (boot-off). Run boot-on '
                                  'to enable it, or remove to uninstall and restore 100%% stock.')
            elif st['state'] == 'temporary_until_power_off':
                result['text'] = ('A volatile Analog (Try) session is running on the N3; switch the goggles off to '
                                  'stop, or run end.')
            elif perm_ready:
                result['text'] = ('The N3 is on %s with a root adb. Run install for Permanent Analog (survives '
                                  'reboot) or try for a one-off RAM session.' % FIRMWARE_WANT)
            elif ram_ready:
                result['text'] = ('The N3 is on %s with a root adb. Run try for a one-off RAM Analog session. The '
                                  'Permanent payload is not built yet (the owner builds b.so and '
                                  'gps.default.so.patched from their own goggles with source/boot/patch_gps_hook.py).'
                                  % FIRMWARE_WANT)
            else:
                result['text'] = ('The N3 is on %s with a root adb, but this package ships the payload as source '
                                  'only: build it from source/ (source/build.sh, and for Permanent the owner builds '
                                  'b.so and the patched gps.default.so from their own goggles with '
                                  'source/boot/patch_gps_hook.py). Not verified on N3 hardware by us (%s).'
                                  % (FIRMWARE_WANT, ISSUE_N3))
            return finish(0)

        # --- install: Permanent (writes /vendor), with stock backup + SHA-256 ---
        if verb == 'install':
            if st['ours']:
                result.update(ok=True, code='done', state=st['state'], writes=list(PERM_WRITES))
                result['n3'].update(ready=True, reason='ok')
                result['text'] = ('Permanent Analog is already installed on the N3%s. Run remove to restore stock.'
                                  % (' (boot-off)' if st['disabled'] else ''))
                return finish(0)
            miss = perm_payload_ready()
            if miss:
                result['n3'].update(reason='payload_not_built', payload_missing=miss[:12])
                result.update(code='failed',
                              text='the Permanent payload is not built into this package (v0.6.0 ships the N3 as '
                                   'source only): build it with source/build.sh, and build b.so and '
                                   'gps.default.so.patched from your OWN goggles with source/boot/patch_gps_hook.py '
                                   '(needs an aarch64 toolchain). Not verified on N3 hardware by us (%s). Nothing '
                                   'was written to the goggles.' % ISSUE_N3)
                return finish(1)
            sha, md5 = backup_stock_gps(run, a.adb, serial, out_dir)
            result['backup'] = {'path': GPS_PATH, 'sha256': sha, 'md5': md5, 'device': STOCK_BAK,
                                'pc': str(out_dir / 'backup' / 'gps.default.so.stock')}
            perm_install(run, a.adb, serial)
            st2 = read_state(a.adb, serial)
            ok = st2['ours']
            result.update(ok=ok, code='done' if ok else 'failed', state=st2['state'], ours=ok,
                          stock_now=False, needs_reboot=True, writes=list(PERM_WRITES))
            result['n3'].update(ready=True, reason='ok' if ok else 'install_unconfirmed')
            if ok:
                result['text'] = ('Permanent Analog installed: it survives reboot. After the next boot, open Switch '
                                  'Aircraft -> Analog FPV. The stock %s is backed up (sha256 %s...) on the device '
                                  '(%s) and under --out/backup; remove restores it exactly, SHA-256 verified. NOT '
                                  'verified on N3 hardware by us (%s). If the goggles will not boot, reflash stock '
                                  'firmware with DJI Assistant 2.' % (GPS_PATH, sha[:12], STOCK_BAK, ISSUE_N3))
            else:
                result['text'] = ('the install did not confirm (gps.default.so is not the patched hook afterward). '
                                  'The stock copy is safe at %s and under --out/backup; run remove to restore stock.'
                                  % STOCK_BAK)
            return finish(0 if ok else 1)

        # --- remove: restore 100% stock, SHA-256 verified ---
        if verb == 'remove':
            if not st['ours'] and not st['vendor_present'] and st['gps_md5'] != GPS_PATCHED_MD5:
                result.update(ok=True, code='done', state=st['state'], ours=False, stock_now=True)
                result['n3'].update(ready=not perm_payload_ready(), reason='ok')
                result['text'] = 'Nothing of ours is installed on the N3; %s is stock. Nothing to remove.' % GPS_PATH
                return finish(0)
            ok, expect_sha, now_sha, now_md5 = perm_remove(run, a.adb, serial, out_dir)
            st2 = read_state(a.adb, serial)
            result.update(ok=ok, code='done' if ok else 'failed', state=st2['state'], ours=st2['ours'],
                          stock_now=ok, needs_reboot=True,
                          backup={'path': GPS_PATH, 'sha256_expected': expect_sha, 'sha256_after': now_sha,
                                  'md5_after': now_md5, 'restored_ok': ok})
            result['n3'].update(ready=not perm_payload_ready(), reason='ok' if ok else 'restore_unconfirmed')
            if ok:
                result['text'] = ('Removed: %s is restored to the exact stock bytes (sha256 %s..., verified) and '
                                  'everything of ours is deleted. Reboot the goggles to finish returning to 100%% '
                                  'stock DJI.' % (GPS_PATH, (expect_sha or '')[:12]))
            else:
                result['text'] = ('the restore did NOT verify by SHA-256 (after: %s, md5 %s; expected %s). Do not '
                                  'reboot into an uncertain state: the PC backup is under --out/backup, and you can '
                                  'reflash stock firmware with DJI Assistant 2.'
                                  % ((now_sha or '?')[:12], now_md5, (expect_sha or '?')[:12]))
            return finish(0 if ok else 1)

        # --- boot-off / boot-on: keep the install, toggle start-at-boot ---
        if verb in ('boot-off', 'boot-on'):
            if not st['ours']:
                result.update(code='refused', text='Permanent Analog is not installed on the N3, so there is nothing '
                                                   'to %s. Run install first.' % verb)
                result['n3']['reason'] = 'not_installed'
                return finish(3)
            set_boot(run, a.adb, serial, enabled=(verb == 'boot-on'))
            st2 = read_state(a.adb, serial)
            result.update(ok=True, code='done', state=st2['state'], ours=True, needs_reboot=True)
            result['n3'].update(ready=True, reason='ok')
            result['text'] = ('Analog will NOT start at the next boot (the install stays; run boot-on to re-enable).'
                              if verb == 'boot-off' else
                              'Analog will start at the next boot again.')
            return finish(0)

        # --- try: RAM Temporary ---
        if verb == 'try':
            miss = payload_ready()
            if miss:
                result['n3'].update(reason='payload_not_built', payload_missing=miss[:12])
                result.update(code='failed',
                              text='the N3 Try payload is not built into this package (v0.6.0 ships the N3 as source '
                                   'only): build it from source/ with source/build.sh (needs an aarch64 toolchain and, '
                                   'for the radio hooks, arm-none-eabi-gcc), then run try again. Not verified on N3 '
                                   'hardware by us yet (%s). Nothing was written to the goggles.' % ISSUE_N3)
                return finish(1)
            if st['running']:
                result.update(ok=True, code='done', text='A volatile Analog session is already running on the N3.')
                result['n3'].update(ready=True, reason='ok')
                return finish(0)
            deploy_and_start(run, a.adb, serial, out_dir)
            st2 = read_state(a.adb, serial)
            running = st2['running']
            result.update(ok=running, code='done' if running else 'failed', state=st2['state'],
                          session=st2['session'], stock_now=False, needs_power_cycle=True, was_running=False)
            result['n3'].update(ready=True, reason='ok')
            result['text'] = ('Volatile Analog is running: on the N3, open Switch Aircraft -> Analog FPV. '
                              'Switch the goggles off to return to 100%% stock DJI. Not verified on N3 hardware by us '
                              'yet (%s).' % ISSUE_N3 if running else
                              'the volatile daemon did not come up; see the run log. Switch the goggles off to be safe.')
            return finish(0 if running else 1)

        # --- end: stop the Temporary, revert the radio ---
        if verb == 'end':
            was = st['running']
            stop_session(run, a.adb, serial)
            st2 = read_state(a.adb, serial)
            result.update(ok=True, code='done', state=st2['state'], session=st2['session'], was_running=was,
                          stock_now=(st2['state'] == 'not_installed'),
                          needs_power_cycle=(st2['state'] == 'temporary_until_power_off'))
            result['n3'].update(ready=not payload_ready(), reason='ok')
            result['text'] = ('Stopped: the radio is reverted to stock DJI O4 and the stock UI restored. Switch the '
                              'goggles off to be fully certain nothing of ours is left.' if was else
                              'Nothing of ours was running. The radio and UI are stock.')
            return finish(0)
        raise Refused('unhandled verb %s' % verb)      # unreachable (choices guard)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        if e.reason:
            result['n3']['reason'] = e.reason
        run.say('REFUSED: %s' % e)
        return finish(3 if e.code not in ('failed',) else 1)
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s (report it: %s)' % (type(e).__name__, e, REPORT_URL))
        run.say('FAILED: %s' % result['text'])
        return finish(1)
    finally:
        if have_lock:
            free_lock(lock)


if __name__ == '__main__':
    sys.exit(main())
