# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.6.0/models/n3/analog_cli_n3.py (no goggles). Every way out prints one JSON line;
a refusal writes nothing to the goggles. A fake adb (a python script behind a .cmd) stands in for the N3, with
env flags for its identity, firmware, root state and whether our volatile daemon is running.

Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_n3.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.6.0' / 'models' / 'n3'
CLI = PKG / 'analog_cli_n3.py'

# Fake adb: logs every call to FAKE_ADB_LOG, answers the reads the CLI makes, and simulates the daemon with a
# marker file (FAKE_ADB_STATE/daemon). Starting the daemon creates it; pkill -x s2_sdr_daemon removes it.
FAKE_ADB = r'''
import os, sys
log = os.environ.get('FAKE_ADB_LOG')
if log:
    open(log, 'a', encoding='utf-8').write(' '.join(sys.argv[1:]) + '\n')
state = os.environ.get('FAKE_ADB_STATE', '.')
marker = os.path.join(state, 'daemon')
a = sys.argv[1:]
if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        n = int(os.environ.get('FAKE_ADB_NDEV', '1'))
        for i in range(n):
            print('FAKE%d\tdevice' % (i + 1))
    sys.exit(0)
if a[:1] == ['-s'] and len(a) >= 3 and a[2] == 'push':
    sys.exit(0)
if a[:1] == ['-s'] and len(a) >= 4 and a[2] == 'shell':
    cmd = a[3]
    if 'getprop ro.build.product' in cmd:
        print(os.environ.get('FAKE_PRODUCT_BUILD', 'e3t_zv300')); sys.exit(0)
    if 'getprop ro.product.device' in cmd:
        print(os.environ.get('FAKE_PRODUCT_DEVICE', 'zv300')); sys.exit(0)
    if cmd.strip().endswith('getprop'):
        print('[ro.build.version.incremental]: [%s]' % os.environ.get('FAKE_FW', '01.00.0900')); sys.exit(0)
    if '; id' in cmd or cmd.strip().endswith(' id') or cmd.strip() == 'id' or cmd.strip().endswith('; id'):
        uid = os.environ.get('FAKE_UID', '0')
        print('uid=%s(x) gid=%s(x) context=u:r:su:s0' % (uid, uid)); sys.exit(0)
    if 's2_sdr_daemon' in cmd and '--daemon' in cmd:
        open(marker, 'w').close(); sys.exit(0)
    if 'pkill -x s2_sdr_daemon' in cmd or 's2_rf_switch.sh revert' in cmd:
        try: os.remove(marker)
        except OSError: pass
        sys.exit(0)
    if 'ps -A' in cmd:          # the CLI greps '[s]2_sdr_daemon' (bracketed), so match on 'ps -A' alone
        if os.path.exists(marker):
            print('u0_a0 1234 1 0 0 0 S s2_sdr_daemon')
        sys.exit(0)
    sys.exit(0)   # every other on-device command (mkdir, chmod, setprop, nohup, rm) just succeeds
sys.exit(0)
'''


def _run(args, adb, tmp, env_extra=None):
    env = dict(os.environ)
    env['FAKE_ADB_LOG'] = str(tmp / 'adb.log')
    env['FAKE_ADB_STATE'] = str(tmp)
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(CLI), *args,
                        '--adb', str(adb), '--lock', str(tmp / 'lock'),
                        '--out', str(tmp / 'run'), '--json'],
                       capture_output=True, text=True, timeout=90, env=env)
    last = r.stdout.strip().splitlines()[-1]
    return r.returncode, json.loads(last)


@pytest.fixture
def adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return cmd


def log_lines(tmp_path):
    p = tmp_path / 'adb.log'
    return p.read_text(encoding='utf-8').splitlines() if p.exists() else []


def writes_in(lines):
    """Any on-device write command in the adb log (push, mkdir, chmod, nohup daemon, setprop, pkill, rm)."""
    bad = ('push', 'mkdir', 'chmod', 'nohup', 'setprop', 'pkill', 'killall', 's2_rf_switch.sh revert', 'touch')
    return [ln for ln in lines if any(w in ln for w in bad)]


# --- refusals that never touch adb ----------------------------------------------------------------

@pytest.mark.parametrize('verb', ['usb-off', 'usb-on', 'pause', 'resume'])
def test_verb_refused_before_adb(adb, tmp_path, verb):
    rc, o = _run([verb, '--accept-risk'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'verb_not_in_n3_v0_6_0'
    assert o['protocol'] == 'menu-cli/1' and o['version'] == 'v0.6.0-alpha'
    assert log_lines(tmp_path) == []            # a refused verb talks to no goggles


@pytest.mark.parametrize('verb', ['try', 'end', 'install', 'remove', 'boot-off', 'boot-on'])
def test_write_needs_risk(adb, tmp_path, verb):
    rc, o = _run([verb], adb, tmp_path)
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False
    assert log_lines(tmp_path) == []


def test_tampered_file_refuses(adb, tmp_path):
    mod = tmp_path / 'n3pkg'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    (mod / 'README.md').write_text('changed', encoding='utf-8')
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(mod / 'analog_cli_n3.py'), 'status',
                        '--adb', str(adb), '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'), '--json'],
                       capture_output=True, text=True, timeout=90)
    o = json.loads(r.stdout.strip().splitlines()[-1])
    assert r.returncode == 3 and o['code'] == 'tampered' and 'README.md' in o['text']
    assert not (tmp_path / 'lock').exists()


def test_busy_lock(adb, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']
    assert (lock / 'owner').exists()


def test_no_adb_binary_refuses(adb, tmp_path):
    rc, o = _run(['status'], tmp_path / 'no-adb.exe', tmp_path)
    assert rc == 3 and o['code'] == 'refused' and 'adb does not run' in o['text']
    assert not (tmp_path / 'lock').exists()


# --- device gates (write nothing) ------------------------------------------------------------------

def test_no_device_needs_service_mode(adb, tmp_path):
    rc, o = _run(['status', '--no-service-mode'], adb, tmp_path, {'FAKE_ADB_EMPTY': '1'})
    assert rc == 3 and o['code'] == 'needs_service_mode' and o['n3']['reason'] == 'no_device'
    assert writes_in(log_lines(tmp_path)) == []


def test_more_than_one_device(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path, {'FAKE_ADB_NDEV': '2'})
    assert rc == 3 and o['n3']['reason'] == 'more_than_one_device'
    assert writes_in(log_lines(tmp_path)) == []


def test_not_n3_refuses(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path,
                 {'FAKE_PRODUCT_BUILD': 'e3t_zv902', 'FAKE_PRODUCT_DEVICE': 'zv902'})
    assert rc == 3 and o['code'] == 'not_goggles3' and o['n3']['reason'] == 'not_n3'
    assert writes_in(log_lines(tmp_path)) == []


def test_wrong_firmware_refuses(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path, {'FAKE_FW': '01.00.1300'})
    assert rc == 3 and o['n3']['reason'] == 'wrong_firmware' and '01.00.1300' in o['text']
    assert writes_in(log_lines(tmp_path)) == []


def test_not_root_refuses(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path, {'FAKE_UID': '2000'})
    assert rc == 3 and o['n3']['reason'] == 'needs_root_adb'
    assert 'needs root ADB on 01.00.0900' in o['text']
    assert writes_in(log_lines(tmp_path)) == []


def test_expect_device_mismatch(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk', '--expect-device', 'OTHER'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device'
    assert writes_in(log_lines(tmp_path)) == []


def test_expect_incremental_mismatch(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk', '--expect-incremental', '32055'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device'
    assert writes_in(log_lines(tmp_path)) == []


# --- status / try / end with a healthy rooted N3 on 01.00.0900 -------------------------------------

def test_status_payload_absent(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['code'] == 'done'
    assert o['n3']['ready'] is False and o['n3']['reason'] == 'payload_not_built'
    assert o['state'] == 'not_installed' and o['stock_now'] is True
    assert o['firmware'] == '01.00.0900'
    assert writes_in(log_lines(tmp_path)) == []      # status is read-only


def test_try_payload_absent_writes_nothing(adb, tmp_path):
    rc, o = _run(['try', '--accept-risk'], adb, tmp_path)
    assert rc == 1 and o['code'] == 'failed' and o['n3']['reason'] == 'payload_not_built'
    assert 'source/build.sh' in o['text']
    assert writes_in(log_lines(tmp_path)) == []      # nothing pushed or started


def _make_built(tmp_path):
    """A fake built payload under a copied module's bin/, so try/status see a complete payload."""
    mod = tmp_path / 'n3built'
    shutil.copytree(PKG, mod, ignore=shutil.ignore_patterns('runs', '__pycache__', 'bin'))
    b = mod / 'bin'
    (b / 'mods').mkdir(parents=True)
    for n in ('s2_usb3_ctl', 's2_sdr_daemon', 'die_probe', 's2_rf_switch.sh',
              's2_ap_hook_g3.bin', 's2_ap_hook.bin', 'libodji_loader.so'):
        (b / n).write_bytes(b'\x7fELF fake %s' % n.encode())
    for m in ('mod_display_hook.so', 'mod_input_guard.so', 'mod_switch_aircraft.so', 'mod_analog_menu.so',
              'mod_sdr_view.so', 'mod_sounds.so', 'mod_background.so', 'mod_cal_hide.so', 'mod_menu_inject.so'):
        (b / 'mods' / m).write_bytes(b'fake so')
    return mod


def _run_mod(mod, args, adb, tmp, env_extra=None):
    env = dict(os.environ)
    env['FAKE_ADB_LOG'] = str(tmp / 'adb.log')
    env['FAKE_ADB_STATE'] = str(tmp)
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(mod / 'analog_cli_n3.py'), *args,
                        '--adb', str(adb), '--lock', str(tmp / 'lock'), '--out', str(tmp / 'run'), '--json'],
                       capture_output=True, text=True, timeout=90, env=env)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


def test_status_payload_present(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['status'], adb, tmp_path)
    assert rc == 0 and o['n3']['ready'] is True and o['n3']['reason'] == 'ok'
    assert o['n3']['perm_ready'] is False and 'try' in o['text']    # RAM payload only; Permanent not built
    assert writes_in(log_lines(tmp_path)) == []


def test_try_then_end_roundtrip(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['try', '--accept-risk'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['code'] == 'done'
    assert o['state'] == 'temporary_until_power_off' and o['needs_power_cycle'] is True
    pushed = [ln for ln in log_lines(tmp_path) if 'push' in ln and 's2_sdr_daemon' in ln]
    assert pushed, 'try must push the daemon'
    # the daemon is now "running"; end stops it and reverts
    rc2, o2 = _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    assert rc2 == 0 and o2['ok'] is True and o2['was_running'] is True
    assert o2['state'] == 'not_installed' and o2['stock_now'] is True
    assert any('s2_rf_switch.sh revert' in ln for ln in log_lines(tmp_path))


def test_end_when_nothing_running(adb, tmp_path):
    mod = _make_built(tmp_path)
    rc, o = _run_mod(mod, ['end', '--accept-risk'], adb, tmp_path)
    assert rc == 0 and o['ok'] is True and o['was_running'] is False


# --- integrity of the committed package ------------------------------------------------------------

def test_sums_cover_every_committed_file():
    listed = {ln.split()[1].lstrip('*') for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
              if ln.strip()}
    files = {str(p.relative_to(PKG)).replace('\\', '/') for p in PKG.rglob('*') if p.is_file()
             and p.name not in ('SHA256SUMS.txt', '.gitattributes') and 'runs' not in p.parts
             and '__pycache__' not in p.parts and 'bin' not in p.relative_to(PKG).parts[:1]}
    assert files == listed


# --- Permanent mode: install / remove / boot, with a FILE-STORING fake adb -------------------------
# This fake adb models a tiny goggles filesystem so install -> remove can be driven end to end and the
# SHA-256 of /vendor/lib64/gps.default.so AFTER remove is checked against the bytes install backed up.
# The known-stock md5 is reported by the device's md5sum (a string the fake prints); the real integrity
# guarantee is the SHA-256 round-trip of the actual stored bytes.
GPS_STOCK_MD5 = '3d16501de7a4ed0d7232eb4611dccd03'
GPS_PATCHED_MD5 = '18512db0aee96d3ad6d94292423e35f3'

FAKE_ADB_FS = r'''
import os, sys
GPS = "/vendor/lib64/gps.default.so"
BAK = "/vendor/odji/gps.default.so.stock"
STOCK_MD5 = "3d16501de7a4ed0d7232eb4611dccd03"
PATCHED_MD5 = "18512db0aee96d3ad6d94292423e35f3"
STOCK_BYTES = b"STOCK-GPS-v1-0123456789abcdef"
PATCHED_BYTES = b"PATCHED-GPS-v1-0123456789abcdef"
st = os.environ.get("FAKE_ADB_STATE", ".")
log = os.environ.get("FAKE_ADB_LOG")
if log:
    open(log, "a", encoding="utf-8").write(" ".join(sys.argv[1:]) + "\n")
def flag(name):
    return os.path.join(st, "fs_" + name)
def have(name):
    return os.path.exists(flag(name))
def setf(name):
    open(flag(name), "w").close()
def clearf(name):
    try: os.remove(flag(name))
    except OSError: pass
a = sys.argv[1:]
if a[:1] == ["devices"]:
    print("List of devices attached")
    if not os.environ.get("FAKE_ADB_EMPTY"):
        print("FAKE1\tdevice")
    sys.exit(0)
if len(a) >= 5 and a[2] == "push":
    local, dest = a[3], a[4]
    if dest == GPS and local.replace("\\", "/").endswith("gps.default.so.patched"):
        setf("gpspatched")
    if dest == BAK:
        setf("stockbak"); setf("odji")
    sys.exit(0)
if len(a) >= 5 and a[2] == "pull":
    dev, local = a[3], a[4]
    if dev == BAK:
        if have("stockbak"):
            open(local, "wb").write(STOCK_BYTES); sys.exit(0)
        sys.exit(1)
    if dev == GPS:
        open(local, "wb").write(PATCHED_BYTES if have("gpspatched") else STOCK_BYTES); sys.exit(0)
    sys.exit(0)
if a[:1] == ["-s"] and len(a) >= 4 and a[2] == "shell":
    cmd = a[3]
    if "getprop ro.build.product" in cmd:
        print(os.environ.get("FAKE_PRODUCT_BUILD", "e3t_zv300")); sys.exit(0)
    if "getprop ro.product.device" in cmd:
        print(os.environ.get("FAKE_PRODUCT_DEVICE", "zv300")); sys.exit(0)
    if cmd.strip().endswith("getprop"):
        print("[ro.build.version.incremental]: [%s]" % os.environ.get("FAKE_FW", "01.00.0900")); sys.exit(0)
    if cmd.strip().endswith(" id") or cmd.strip() == "id":
        uid = os.environ.get("FAKE_UID", "0")
        print("uid=%s(x) gid=%s(x) context=u:r:su:s0" % (uid, uid)); sys.exit(0)
    if "md5sum" in cmd:
        if "gps.default.so.stock" in cmd:
            if have("stockbak"):
                print("%s  %s" % (STOCK_MD5, BAK))
        elif "gps.default.so" in cmd:
            print("%s  %s" % (PATCHED_MD5 if have("gpspatched") else STOCK_MD5, GPS))
        sys.exit(0)
    if "[ -e " in cmd:
        if "/data/local/tmp/odji/DISABLED" in cmd:
            yes = have("disabled")
        elif "gps.default.so.stock" in cmd:
            yes = have("stockbak")
        elif "/vendor/odji" in cmd:
            yes = have("odji")
        else:
            yes = False
        print("__Y__" if yes else "__N__"); sys.exit(0)
    if "ps -A" in cmd:
        if os.path.exists(os.path.join(st, "daemon")):
            print("u0_a0 1234 1 0 0 0 S s2_sdr_daemon")
        sys.exit(0)
    # mutations (apply every match, print nothing)
    if "s2_sdr_daemon" in cmd and "--daemon" in cmd:
        open(os.path.join(st, "daemon"), "w").close()
    if "pkill -x s2_sdr_daemon" in cmd or "s2_rf_switch.sh revert" in cmd:
        try: os.remove(os.path.join(st, "daemon"))
        except OSError: pass
    if "mv -f /vendor/lib64/gps.default.so.restore /vendor/lib64/gps.default.so" in cmd:
        clearf("gpspatched")
    if "rm -rf /vendor/odji" in cmd:
        clearf("odji"); clearf("stockbak")
    if "rm -rf /data/local/tmp/odji" in cmd:
        clearf("disabled")
    if "touch /data/local/tmp/odji/DISABLED" in cmd:
        setf("disabled")
    if "rm -f /data/local/tmp/odji/DISABLED" in cmd:
        clearf("disabled")
    if "mkdir -p /vendor/odji" in cmd:
        setf("odji")
    sys.exit(0)
sys.exit(0)
'''


@pytest.fixture
def adb_fs(tmp_path):
    py = tmp_path / 'fake_adb_fs.py'
    py.write_text(FAKE_ADB_FS, encoding='utf-8')
    cmd = tmp_path / 'adb_fs.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return cmd


def _make_built_perm(tmp_path):
    """A copied module with a full RAM payload plus the owner-built Permanent bits (b.so, patched gps)."""
    mod = _make_built(tmp_path)
    (mod / 'bin' / 'b.so').write_bytes(b'\x7fELF fake b.so boot trigger')
    (mod / 'bin' / 'gps.default.so.patched').write_bytes(b'PATCHED-GPS-v1-0123456789abcdef')
    return mod


def test_install_payload_absent_writes_nothing(adb_fs, tmp_path):
    rc, o = _run_mod(PKG, ['install', '--accept-risk'], adb_fs, tmp_path)   # PKG has no bin/
    assert rc == 1 and o['code'] == 'failed' and o['n3']['reason'] == 'payload_not_built'
    assert 'patch_gps_hook.py' in o['text']
    assert not any('push' in ln and 'gps.default.so' in ln for ln in log_lines(tmp_path))


def test_install_then_remove_roundtrip_sha_matches(adb_fs, tmp_path):
    mod = _make_built_perm(tmp_path)
    # install: backs up stock, installs the hook; afterwards gps.default.so is "ours"
    rc, o = _run_mod(mod, ['install', '--accept-risk'], adb_fs, tmp_path)
    assert rc == 0 and o['ok'] is True and o['code'] == 'done', o
    assert o['state'] == 'installed' and o['ours'] is True and o['needs_reboot'] is True
    assert o['backup'] and o['backup']['sha256'] and o['model'] == 'e3t_zv300'
    install_sha = o['backup']['sha256']
    assert any('push' in ln and 'gps.default.so.patched' in ln for ln in log_lines(tmp_path))
    # remove: restores the exact stock bytes and verifies the SHA-256
    rc2, o2 = _run_mod(mod, ['remove', '--accept-risk'], adb_fs, tmp_path)
    assert rc2 == 0 and o2['ok'] is True and o2['code'] == 'done', o2
    assert o2['state'] == 'not_installed' and o2['stock_now'] is True and o2['ours'] is False
    b = o2['backup']
    assert b['restored_ok'] is True
    assert b['sha256_after'] == b['sha256_expected'] == install_sha   # stock restored byte-for-byte


def test_remove_when_already_stock_is_noop(adb_fs, tmp_path):
    mod = _make_built_perm(tmp_path)
    rc, o = _run_mod(mod, ['remove', '--accept-risk'], adb_fs, tmp_path)
    assert rc == 0 and o['ok'] is True and 'Nothing to remove' in o['text']
    assert not any('mv -f' in ln for ln in log_lines(tmp_path))


def test_boot_off_then_on(adb_fs, tmp_path):
    mod = _make_built_perm(tmp_path)
    rc, _o = _run_mod(mod, ['install', '--accept-risk'], adb_fs, tmp_path)
    assert rc == 0
    rc1, o1 = _run_mod(mod, ['boot-off', '--accept-risk'], adb_fs, tmp_path)
    assert rc1 == 0 and o1['ok'] is True and o1['state'] == 'installed_boot_off'
    rc2, o2 = _run_mod(mod, ['boot-on', '--accept-risk'], adb_fs, tmp_path)
    assert rc2 == 0 and o2['ok'] is True and o2['state'] == 'installed'


def test_boot_off_without_install_refuses(adb_fs, tmp_path):
    mod = _make_built_perm(tmp_path)
    rc, o = _run_mod(mod, ['boot-off', '--accept-risk'], adb_fs, tmp_path)
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'not_installed'


def test_dispatcher_lock_held_and_unknown_args(adb_fs, tmp_path):
    # the dispatcher holds C:/dev/.goggles-lock (ANALOG_LOCK_HELD=1) and may pass options we do not know
    rc, o = _run_mod(PKG, ['status', '--channel', 'R1', '--some-future-flag'], adb_fs, tmp_path,
                     {'ANALOG_LOCK_HELD': '1'})
    assert rc == 0 and o['ok'] is True
    assert o['message'] == o['text'] and o['model'] == 'e3t_zv300'    # dispatcher JSON superset
    assert not (tmp_path / 'lock').exists()                          # our lock was not taken
