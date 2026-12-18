#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli_n3.py - Shramko Analog FPV Link v0.6.0-alpha, DJI Goggles N3 module (firmware 01.00.0900).

Experimental Try: analog 5.8 GHz in the N3's own radio, 100% volatile (RAM only). Everything it deploys lives
under /data/local/tmp/odji/ -- it never writes /vendor or /system, so switching the goggles off and on always
restores 100% stock DJI. There is no Permanent mode for the N3 in v0.6.0: install/remove and the boot/usb/pause
verbs refuse with a plain line.

This is the entry the Shramko Goggles Link dispatcher runs for the N3 (docs/goggles-link-contract.md, protocol
menu-cli/1). The dispatcher calls it as  models/n3/analog_cli_n3.py <verb> [options]  and reads the same JSON
object the Goggles 3 entry prints.

    python analog_cli_n3.py status [--json]                read-only: what of ours is on the N3, and if it is ready
    python analog_cli_n3.py try --accept-risk [--json]     Temporary (RAM): ANALOG until the goggles are switched off
    python analog_cli_n3.py end --accept-risk [--json]     stop the Temporary now and revert the radio to stock

Entry onto the N3: the N3's adb is not root by default. v0.6.0 brings NO new exploit. It uses a root adb that is
already open on firmware 01.00.0900 (opened by the owner, e.g. with Shramko Goggles Link's experimental N3 path).
When adb does not see a rooted N3 on 01.00.0900, every verb refuses and writes nothing.

NOT VERIFIED ON N3 HARDWARE. There is no N3 on the maintainer's bench. The on-goggles binaries are built from the
sources under source/ by source/build.sh and are not committed to the repository; owners verify on real hardware
(issue #73). When the built payload (bin/) is absent, try refuses with payload_not_built and writes nothing.

Options: --adb PATH (default: adb on PATH, or $ANALOG_ADB), --out DIR (run folder), --lock DIR, --serial SERIAL,
--expect-device SERIAL, --expect-incremental N (firmware build; refuse before any change when the one adb device
is another one), --label TEXT, --no-service-mode (accepted for contract parity; the N3 module never launches an
installer, so with no device it answers needs_service_mode either way), --ggl-setup PATH (accepted and ignored on
the N3). With --json the last line of standard output is one JSON object (contract menu-cli/1); the log goes to
standard error. Exit codes: 0 done, 1 failed, 2 the risk was not accepted, 3 refused (nothing was changed), 64
wrong arguments.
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

VERBS_REFUSED = {
    'install': 'Permanent mode is not available for the N3 in v0.6.0 (Try only: RAM, reboot = stock DJI).',
    'remove': 'Permanent mode is not available for the N3 in v0.6.0, so there is nothing to remove. '
              'A Temporary (Try) session is ended by end, or by switching the goggles off.',
    'boot-off': 'The N3 has no Permanent install in v0.6.0, so there is nothing to keep from starting at power-on.',
    'boot-on': 'The N3 has no Permanent install in v0.6.0, so there is nothing to start at power-on.',
    'usb-off': "The N3 module does not change the goggles' USB mode in v0.6.0.",
    'usb-on': "The N3 module does not change the goggles' USB mode in v0.6.0.",
    'pause': 'pause is for the Permanent mode, which the N3 does not have in v0.6.0. Use end to stop a Try session.',
    'resume': 'resume is for the Permanent mode, which the N3 does not have in v0.6.0. Use try to start again.',
}
ALL_VERBS = ['status', 'try', 'end'] + sorted(VERBS_REFUSED)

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


def adb_cmd(adb, *args, timeout=60):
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


def sh(adb, serial, cmd, timeout=60):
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
    """True when the adb shell is uid 0 (the root adb the N3 Try needs). Reads `id`, as Goggles Link's N3 report."""
    rc, out, _ = sh(adb, serial, 'id')
    if rc != 0:
        return False
    m = re.search(r'\buid=(\d+)', out)
    return bool(m and m.group(1) == '0')


def payload_ready():
    """The names missing from bin/ for a RAM Try, or [] when the whole payload is built and present."""
    if not BIN_DIR.is_dir():
        return ['bin/ (run source/build.sh)']
    miss = [n for n, _dest, _x in PAYLOAD_BINS if not (BIN_DIR / n).is_file()]
    miss += ['mods/' + m for m in PAYLOAD_MODS if not (BIN_DIR / 'mods' / m).is_file()]
    return miss


def device_state(adb, serial):
    """Read-only: is our volatile daemon running on the N3 right now. Returns (state, session_dict)."""
    rc, out, _ = sh(adb, serial, "ps -A 2>/dev/null | grep -E '[s]2_sdr_daemon' || true")
    running = bool(out.strip()) if rc == 0 else False
    session = {'running': running, 'healthy': running, 'mode': 'start' if running else None}
    return ('temporary_until_power_off' if running else 'not_installed'), session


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
        a = ap.parse_args(argv)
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
              'text': '', 'state': None, 'run_dir': None, 'result': None, 'tinkerglass_usb': None,
              'stock_now': None, 'needs_power_cycle': None, 'firmware': None, 'pinned_bundle': None,
              'label': a.label or None, 'ours': None, 'ours_reason': None, 'session': None, 'was_running': None,
              'mode_kept': None, 'features': list(FEATURES),
              'n3': {'model': MODEL, 'ready': False, 'reason': None, 'firmware_want': FIRMWARE_WANT}}

    def finish(rc):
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

    lock = Path(a.lock)
    have_lock = False
    try:
        bad = check_sums(HERE) + ['%s (not in SHA256SUMS.txt)' % n for n in unlisted_code(HERE)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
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
        fw = read_firmware(a.adb, serial)
        result['firmware'] = fw or None
        if a.expect_incremental and norm_fw(fw) != norm_fw(a.expect_incremental):
            raise Refused('the goggles firmware is %s, not the expected build %s: nothing was changed'
                          % (fw or '?', a.expect_incremental), code='wrong_device')
        if norm_fw(fw) != norm_fw(FIRMWARE_WANT):
            raise Refused('the N3 firmware is %s, but the experimental Try is only for %s: nothing was changed'
                          % (fw or 'unknown', FIRMWARE_WANT), reason='wrong_firmware')
        # root adb is the entry; nothing of ours is written without it
        if not is_root(a.adb, serial):
            raise Refused('needs root ADB on %s: the N3 adb shell is not uid 0. Open a root adb first (v0.6.0 brings '
                          'no new exploit); nothing was written.' % FIRMWARE_WANT, reason='needs_root_adb')

        result['n3'].update(product=pb or pd)
        state, session = device_state(a.adb, serial)
        result.update(state=state, session=session,
                      stock_now=(state == 'not_installed'), needs_power_cycle=(state != 'not_installed'))

        # --- status: read-only ---
        if verb == 'status':
            miss = payload_ready()
            ready = not miss
            result['n3'].update(ready=ready, reason='ok' if ready else 'payload_not_built',
                                payload_missing=miss[:12])
            result.update(ok=True, code='done')
            if state != 'not_installed':
                result['text'] = 'A volatile Analog (Try) session is running on the N3; switch the goggles off to stop.'
            elif ready:
                result['text'] = 'The N3 is ready on %s with a root adb; run try to start the volatile Analog session.' % FIRMWARE_WANT
            else:
                result['text'] = ('The N3 is on %s with a root adb, but this package ships the Try payload as source '
                                  'only: build it from source/ (source/build.sh) or wait for a built release. Not yet '
                                  'verified on N3 hardware (%s).' % (FIRMWARE_WANT, ISSUE_N3))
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
                                   'hardware yet (%s). Nothing was written to the goggles.' % ISSUE_N3)
                return finish(1)
            if state != 'not_installed':
                result.update(ok=True, code='done', text='A volatile Analog session is already running on the N3.')
                result['n3'].update(ready=True, reason='ok')
                return finish(0)
            deploy_and_start(run, a.adb, serial, out_dir)
            state, session = device_state(a.adb, serial)
            result.update(ok=(state == 'temporary_until_power_off'),
                          code='done' if state == 'temporary_until_power_off' else 'failed',
                          state=state, session=session, stock_now=False, needs_power_cycle=True,
                          was_running=False)
            result['n3'].update(ready=True, reason='ok')
            result['text'] = ('Volatile Analog is running: on the N3, open Switch Aircraft -> Analog FPV. '
                              'Switch the goggles off to return to 100%% stock DJI. Not verified on N3 hardware yet (%s).'
                              % ISSUE_N3 if result['ok'] else
                              'the volatile daemon did not come up; see the run log. Switch the goggles off to be safe.')
            return finish(0 if result['ok'] else 1)

        # --- end: stop the Temporary, revert the radio ---
        if verb == 'end':
            was = state != 'not_installed'
            stop_session(run, a.adb, serial)
            state, session = device_state(a.adb, serial)
            result.update(ok=True, code='done', state=state, session=session, was_running=was,
                          stock_now=(state == 'not_installed'), needs_power_cycle=(state != 'not_installed'))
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
