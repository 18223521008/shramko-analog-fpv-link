#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""analog_cli.py - Shramko Analog FPV Link v0.5.1-alpha: analog in DJI Goggles 3's own menu (firmware 01.00.1600).

The same commands as analog_menu.sh, with no Git Bash: Python 3.9 or newer (standard library only) and adb.
It is also the entry that Shramko Goggles Link runs (docs/goggles-link-contract.md, protocol menu-cli/1).

    python analog_cli.py status [--json]                  read-only: what of ours is on the goggles
    python analog_cli.py try --accept-risk [--json]       Temporary: ANALOG in Select Aircraft until power-off
    python analog_cli.py end --accept-risk [--json]       end the Temporary now
    python analog_cli.py install --accept-risk [--json]   Permanent: ANALOG in Select Aircraft after every power-on
    python analog_cli.py remove --accept-risk [--json]    back to stock, checked against the backup taken at install
    python analog_cli.py boot-off --accept-risk [--json]  keep it installed, do not start it at power-on (boot-on: again)

Options: --adb PATH (default: adb on PATH), --ggl-setup PATH (a Shramko Goggles Link installer, run only when its
SHA-256 is one listed below, to turn on service mode), --out DIR (run folder), --lock DIR, --serial SERIAL,
--expect-device SERIAL and --expect-incremental N (refuse before any change when the one adb device is another one),
--label TEXT (a run label echoed in the result and the run folder's name), --no-service-mode (when adb sees no
device, stop with needs_service_mode and start nothing: for a program that turns service mode on itself).
With --json the last line of standard output is one JSON object (contract menu-cli/1); the log goes to standard error.
Exit codes: 0 done, 1 failed, 2 the risk was not accepted, 3 refused (nothing was changed), 64 wrong arguments.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

VERSION = 'v0.5.1-alpha'
PROTOCOL = 'menu-cli/1'
PINNED_BUNDLE = '0.3.0-dev-f5042f0'     # the tinkerglass this package installs: any other version is not ours
HERE = Path(__file__).resolve().parent
MENU_DIR = HERE / 'menu' / 'orchestrator'
BUNDLE_DIR = HERE / 'menu' / 'goggles-mods' / 'dist-tinkerglass'
REPORT_URL = 'https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/57'
GGL_PAGE = 'https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/'
# Shramko Goggles Link installers 1.6.6 to 1.7.0, the same list as v0.5/analog_menu.sh and oneclick-v0.4 tools.json
GGL_SHAS = frozenset((
    'def2c05aae8268c81945357067b5f7dfd152e72080079b6617139e07a189a385',
    'e119ffd98f3e390a42ee9ca41394797732043e6ac9144e1855ece0ce5396c282',
    'e626dfc34b201c2f2a1e6c541932721c6ea1f68e726e9b1f2b7e46d4ea1c7908',
    '628d84fab3d82a7c6810d8bead8bd10c0e16954f705e8230e22a59d52f8dd50b',
    'e8395676cd386c727aff69f3b5ea3103268f485db393d58b432500df0dabad2f',
))
# what each command does in analog_menu.py, and the plain-words result when it is done
VERBS = {
    'status': ('status', None),
    'try': ('try', 'ANALOG is in the goggles\' Select Aircraft list until you switch the goggles off.'),
    'end': ('uninstall', 'The Temporary mode is ended; nothing of it is left on the goggles.'),
    'install': ('install', "ANALOG is installed: it is in Select Aircraft after every power-on. tinkerglass' own USB "
                           'mode is off.'),
    'remove': ('uninstall', 'Removed: the goggles are back to stock, checked against the backup.'),
    'boot-off': ('boot-off', 'It stays installed but does not start at power-on.'),
    'boot-on': ('boot-on', 'It starts at power-on again.'),
    'usb-off': ('usb-off', "From the next power-on tinkerglass' own USB mode stays off: Shramko Goggles Link works with "
                           'these goggles, and ANALOG stays in Select Aircraft.'),
    'usb-on': ('usb-on', "From the next power-on tinkerglass' own USB mode is on again (its web app and PC Display use "
                         'it; any program on this PC can then write files on the goggles; Shramko Goggles Link stops on '
                         'goggles in it).'),
}
DJI_ASSISTANT = ('dji assistant 2.exe', 'djiservice.exe', 'djiservicecore.exe', 'djibrowser.exe')


class Refused(Exception):
    """Stopped before anything on the goggles was changed. `code` is the contract's machine word."""

    def __init__(self, text, code='refused'):
        super().__init__(text)
        self.code = code


class Run:
    def __init__(self, verb, as_json, out_dir):
        self.verb, self.as_json, self.dir = verb, as_json, out_dir
        self.lines = []
        self.stream = sys.stderr if as_json else sys.stdout     # taken now: run_menu redirects stdout later

    def say(self, text):
        line = '%s %s' % (time.strftime('%H:%M:%S'), text)
        self.lines.append(line)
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


def assistant_open():
    """True when DJI Assistant 2 or its service runs (Windows only; elsewhere False). ANALOG_TEST_TASKLIST: tests."""
    test = os.environ.get('ANALOG_TEST_TASKLIST')
    if test:
        text = Path(test).read_text(encoding='utf-8', errors='replace')
    elif os.name == 'nt':
        try:
            text = subprocess.run(['tasklist'], capture_output=True, text=True, timeout=30).stdout
        except (OSError, subprocess.SubprocessError):
            return False
    else:
        return False
    names = {ln.strip().strip('"').split('  ')[0].strip().lower() for ln in text.splitlines()}
    return any(n in names for n in DJI_ASSISTANT)


def adb_cmd(adb, *args, timeout=30):
    try:
        r = subprocess.run([adb, *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or '').replace('\r', '')
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)


def adb_devices(adb):
    rc, out = adb_cmd(adb, 'devices')
    if rc != 0:
        return None
    return [ln.split('\t')[0] for ln in out.splitlines()[1:] if ln.endswith('\tdevice')]


def pick_ggl_setup(explicit):
    cands = []
    if explicit:
        cands.append(Path(explicit))
    dl = Path(os.environ.get('USERPROFILE') or Path.home()) / 'Downloads'
    if dl.is_dir():
        cands += sorted(dl.glob('ShramkoGogglesLink-Setup*.exe'), reverse=True)
    for c in cands:
        if c.is_file() and sha256_file(c) in GGL_SHAS:
            return c
    return None


def bring_up_adb(run, adb, ggl_setup, service_mode=True):
    devs = adb_devices(adb)
    if devs is None:
        raise Refused('adb does not run (%s): install Android platform-tools or pass --adb' % adb)
    if devs:
        return devs
    if not service_mode:
        raise Refused('adb does not see the goggles: turn on service mode first; nothing was started',
                      code='needs_service_mode')
    if assistant_open():
        raise Refused('DJI Assistant 2 or its DJIService is running: close DJI Assistant 2 first; never start this '
                      'during a firmware update')
    setup = pick_ggl_setup(ggl_setup)
    if setup is None:
        raise Refused('adb does not see the goggles, and no Shramko Goggles Link installer (1.6.6 to 1.7.0) with a '
                      'known SHA-256 was found to turn on service mode: download it from %s into Downloads, '
                      'or pass --ggl-setup' % GGL_PAGE, code='needs_service_mode')
    run.say('Shramko Goggles Link: turning on service mode until the goggles are switched off (up to 10 min)')
    log = (run.dir / 'goggles_link.txt') if run.dir else None
    try:
        with open(log or os.devnull, 'w', encoding='utf-8') as f:
            subprocess.run([str(setup), '--cli', '--scan-report', '--no-update-check'], stdout=f,
                           stderr=subprocess.STDOUT, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        raise Refused('Shramko Goggles Link could not turn on service mode (%s)' % e, code='needs_service_mode')
    t0 = time.time()
    while time.time() - t0 < 180:
        devs = adb_devices(adb) or []
        if devs:
            return devs
        time.sleep(5)
    raise Refused('no adb device 3 minutes after Shramko Goggles Link (see %s)' % log, code='needs_service_mode')


def take_lock(lock, verb):
    try:
        lock.mkdir(parents=False)
    except FileExistsError:
        try:
            owner = (lock / 'owner').read_text(encoding='utf-8', errors='replace')[:90].strip()
        except OSError:
            owner = '?'
        raise Refused('another session holds %s (%s); if none runs, delete that folder' % (lock, owner), code='busy')
    (lock / 'owner').write_text('analog %s %s, pid %d, %s\n' % (VERSION, verb, os.getpid(),
                                                                  time.strftime('%Y-%m-%d %H:%M:%S')), encoding='utf-8')


def free_lock(lock):
    try:
        (lock / 'owner').unlink()
    except OSError:
        pass
    try:
        lock.rmdir()
    except OSError:
        pass


def power_fields(st, usb_config):
    """From a status result and the goggles' sys.usb.config: tinkerglass' USB mode now and at the next power-on, whether
    the goggles are stock right now, and whether a power-off and on is still needed to reach what they will settle to
    (a Temporary that runs, a removed version still in memory, a USB layout that changes at the next power-on)."""
    import analog_menu  # noqa: E402 - loaded by run_menu before this is called
    st = st if isinstance(st, dict) else {}
    tgd = st.get('tgd') if isinstance(st.get('tgd'), dict) else None
    state = st.get('state')
    usb = analog_menu.usb_summary(tgd)
    now = ('tinkerglass' in usb_config) if usb_config is not None else usb['now']
    session = bool(((tgd or {}).get('session') or {}).get('running'))
    stock_now = state == 'not_installed' and not now and not session
    needs = (state in ('leftovers', 'temporary_until_power_off') or bool(now) != bool(usb['at_power_on'])
             or (session and state != 'on_at_power_on'))
    return {'now': now, 'at_power_on': usb['at_power_on']}, stock_now, bool(needs)


def run_menu(run, argv):
    """analog_menu.main in this process; returns (rc, its result dict or None, the error line or '')."""
    sys.path.insert(0, str(MENU_DIR))
    import analog_menu  # noqa: E402 - from menu/orchestrator, after the sums were checked
    said = []

    def out(line):
        said.append(str(line))
        run.say(str(line))
    buf = io.StringIO()
    with redirect_stdout(buf):          # prints of the helpers it calls go to the log, never into the JSON line
        rc = analog_menu.main(argv, out=out)
    for ln in buf.getvalue().splitlines():
        run.say(ln)
    res = None
    if rc == 0 and said:
        try:
            res = json.loads(said[-1])
        except ValueError:
            res = None
    err = '' if rc == 0 else (said[-1] if said else 'analog_menu.py ended with exit code %s' % rc)
    return rc, res, err


def main(argv=None):
    ap = argparse.ArgumentParser(prog='analog_cli.py', description=__doc__.split('\n')[0])
    ap.add_argument('verb', choices=sorted(VERBS))
    ap.add_argument('--accept-risk', action='store_true')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--adb', default=os.environ.get('ANALOG_ADB') or 'adb')
    ap.add_argument('--ggl-setup', default=os.environ.get('ANALOG_GGL_SETUP'))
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
    verb = a.verb
    menu_cmd, done_text = VERBS[verb]
    result = {'contract': 1, 'protocol': PROTOCOL, 'version': VERSION, 'verb': verb, 'ok': False, 'code': 'failed',
              'text': '', 'state': None, 'run_dir': None, 'result': None, 'tinkerglass_usb': None,
              'stock_now': None, 'needs_power_cycle': None, 'firmware': None, 'pinned_bundle': PINNED_BUNDLE,
              'label': a.label or None}

    def finish(rc):
        if run.dir:
            (run.dir / 'result.json').write_text(json.dumps(result, indent=1, default=str) + '\n', encoding='utf-8')
        if a.json:
            print(json.dumps(result, default=str, ensure_ascii=False), flush=True)
        else:
            print(('DONE: ' if result['ok'] else 'STOPPED: ') + result['text'], flush=True)
        return rc

    run = Run(verb, a.json, None)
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
        bad = check_sums(HERE) + ['menu/goggles-mods/dist-tinkerglass/' + n for n in check_sums(BUNDLE_DIR)]
        if bad:
            raise Refused('these files differ from the pinned SHA-256: %s; download the release again'
                          % ', '.join(bad[:5]), code='tampered')
        take_lock(lock, verb)
        have_lock = True
        run.say('Shramko Analog FPV Link %s: %s (run folder %s)' % (VERSION, verb, out_dir))
        devs = bring_up_adb(run, a.adb, a.ggl_setup, service_mode=not a.no_service_mode)
        if len(devs) != 1:
            raise Refused('more than one adb device: leave only the DJI Goggles 3 connected')
        if a.serial and devs[0] != a.serial:
            raise Refused('the adb device is %s, not %s' % (devs[0], a.serial), code='wrong_device')
        if a.expect_device and devs[0] != a.expect_device:
            raise Refused('the adb device is %s, not the expected %s: nothing was changed' % (devs[0], a.expect_device),
                          code='wrong_device')
        rc, model = adb_cmd(a.adb, '-s', devs[0], 'shell', 'ulimit -c 0; getprop ro.product.device')
        if rc != 0 or 'zv902' not in model:
            raise Refused('the adb device is not a DJI Goggles 3 (e3t_zv902)', code='not_goggles3')
        rc, inc = adb_cmd(a.adb, '-s', devs[0], 'shell', 'ulimit -c 0; getprop ro.build.version.incremental')
        result['firmware'] = inc.strip() if rc == 0 else None
        if a.expect_incremental and result['firmware'] != a.expect_incremental:
            raise Refused('the goggles have firmware build %s, not the expected %s: nothing was changed'
                          % (result['firmware'], a.expect_incremental), code='wrong_device')

        def settle(st):
            """The power fields from a status result, with the USB layout read from the goggles themselves."""
            rc_u, cfg = adb_cmd(a.adb, '-s', devs[0], 'shell', 'ulimit -c 0; getprop sys.usb.config')
            usb, stock, needs = power_fields(st, cfg.strip() if rc_u == 0 else None)
            result.update(tinkerglass_usb=usb, stock_now=stock, needs_power_cycle=needs)
        base = [menu_cmd, '--adb', a.adb, '--serial', devs[0],
                '--zip', str(BUNDLE_DIR / 'tinkerglass-0.3.0-dev-f5042f0.zip')]
        if verb == 'end':       # end only a Temporary (or what one left); a Permanent install is removed by remove
            rc, st, err = run_menu(run, ['status'] + base[1:])
            if rc != 0:
                raise Refused('status failed: %s' % err)
            state = (st or {}).get('state')
            if state == 'not_installed':
                result.update(ok=True, code='done', state=state,
                              text='Nothing of ours runs or is left on the goggles.')
                settle(st)
                return finish(0)
            if state not in ('temporary_until_power_off', 'leftovers'):
                raise Refused('the goggles have the Permanent mode (state %s): use remove to take it off' % state)
        argv_menu = base + ([] if verb == 'status' else ['--accept-risk'])
        run.say('running: analog_menu.py %s' % menu_cmd)
        rc, res, err = run_menu(run, argv_menu)
        if rc != 0:
            result.update(code='failed', text=err or 'analog_menu.py failed')
            run.say('FAILED: %s' % result['text'])
            return finish(1)
        state = (res or {}).get('state')
        text = done_text or 'State of the goggles: %s.' % state
        result.update(ok=True, code='done', state=state, result=res, text=text)
        st = res if isinstance(res, dict) and 'tgd' in res and 'state' in res else None
        if st is None:                  # a verb that changed the goggles: read where they are now (read-only)
            rc2, st, err2 = run_menu(run, ['status'] + base[1:])
            if rc2 != 0:
                st = None
                run.say('status after %s failed: %s' % (verb, err2))
            elif state is None:
                result['state'] = (st or {}).get('state')
        if st is not None:
            settle(st)
        run.say('DONE: %s' % verb)
        return finish(0)
    except Refused as e:
        result.update(code=e.code, text=str(e))
        run.say('REFUSED: %s' % e)
        return finish(3)
    except Exception as e:  # noqa: BLE001 - the JSON line must still come out
        result.update(code='failed', text='%s: %s (report it: %s)' % (type(e).__name__, e, REPORT_URL))
        run.say('FAILED: %s' % result['text'])
        return finish(1)
    finally:
        if have_lock:
            free_lock(lock)


if __name__ == '__main__':
    sys.exit(main())
