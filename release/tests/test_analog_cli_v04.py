# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.6.0/legacy-1400/analog_cli.py (no goggles): every way out prints one JSON line and changes
nothing. Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_v04.py"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.4'                       # the published one-click package
ENTRY = Path(__file__).resolve().parents[1] / 'v0.6.0' / 'legacy-1400'    # the menu-cli/1 entry that drives it


def run(pkg, tmp, *args, env=None):
    e = dict(os.environ)
    for name in ('ANALOG_ADB', 'ANALOG_BASH', 'ANALOG_HOME', 'ANALOG_GGL_SETUP', 'LOCALAPPDATA'):
        e.pop(name, None)          # never pick up real tools, a runs folder or a tools folder from the environment
    e['ANALOG_RUNS'] = str(tmp / 'runs')
    if env:
        e.update(env)
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), *args, '--json'],
                       capture_output=True, text=True, timeout=60, env=e)
    lines = r.stdout.strip().splitlines()
    assert lines, r.stdout + r.stderr
    return r.returncode, json.loads(lines[-1])


@pytest.fixture
def pkg(tmp_path):
    # the repository layout: release/v0.6.0/legacy-1400/analog_cli.py drives release/v0.4/analog_v04.sh
    entry = tmp_path / 'release' / 'v0.6.0' / 'legacy-1400'
    shutil.copytree(ENTRY, entry, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    dst = tmp_path / 'release' / 'v0.4'
    shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    if not (dst / 'SHA256SUMS.txt').is_file():
        # This branch sits on the fork's main because a current-main base drags the CI workflow change into the
        # push, which the FPV token (no `workflow` scope) may not send; the PR still runs on the merge ref, where
        # the real package is there. Stand in just enough of the package for the offline checks below to run here.
        lines = []
        for name in ('bin/analog_view', 'bin/radio_hook.bin', 'bin/libshramko_gui.so'):
            p = dst / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'stub')
            lines.append('%s *%s' % (hashlib.sha256(b'stub').hexdigest(), name))
        (dst / 'SHA256SUMS.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return entry


def app_of(pkg):
    """The v0.4 package folder next to the entry folder the fixture returns."""
    return pkg.parents[1] / 'v0.4'


@pytest.fixture
def bash_stub(tmp_path):
    """A stand-in for Git Bash: find_bash only checks that ANALOG_BASH points at an existing file."""
    b = tmp_path / 'bash-stub'
    b.write_text('', encoding='utf-8')
    return str(b)


def test_write_needs_risk(pkg, tmp_path):
    rc, o = run(pkg, tmp_path, 'try', '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False and o['protocol'] == 'menu-cli/1'


def test_status_idle_without_bash_or_adb(pkg, tmp_path):
    """status is read-only: with no session it touches nothing, so it works with no Git Bash and no adb around."""
    rc, o = run(pkg, tmp_path, 'status', '--out', str(tmp_path / 'run'))
    assert rc == 0 and o['ok'] and o['code'] == 'done' and o['state'] == 'idle' and o['stock_now'] is True, o
    assert json.loads((tmp_path / 'run' / 'result.json').read_text(encoding='utf-8'))['state'] == 'idle'


def test_end_no_session(pkg, tmp_path):
    rc, o = run(pkg, tmp_path, 'end', '--accept-risk', '--out', str(tmp_path / 'run'))
    assert rc == 0 and o['ok'] and o['state'] == 'idle', o


def test_end_cleans_a_dead_session_state(pkg, tmp_path):
    runs = tmp_path / 'runs'
    runs.mkdir()
    old = tmp_path / 'dead-run'                       # no .child.pid: whatever ran it is gone
    (runs / 'last_run.state').write_text('started %s\n' % old, encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'end', '--accept-risk', '--out', str(tmp_path / 'run'))
    assert rc == 0 and o['ok'] and o['state'] == 'idle', o
    assert (runs / 'last_run.state').read_text(encoding='utf-8').startswith('finished ')


def test_busy_lock_is_never_taken(pkg, tmp_path, bash_stub):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--lock', str(lock), '--out', str(tmp_path / 'run'),
                env={'ANALOG_BASH': bash_stub})
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']
    assert (lock / 'owner').exists()        # never takes over or deletes another session's lock


def test_stale_lock_of_a_killed_cli_is_taken(pkg, tmp_path, bash_stub):
    lock = tmp_path / 'lock'
    lock.mkdir()
    dead = subprocess.Popen([sys.executable, '-c', 'pass'])
    dead.wait()
    (lock / 'owner').write_text('analog v0.4.2-alpha try, pid %d, 2026-12-13 10:00:00\n' % dead.pid,
                                encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(tmp_path / 'no-adb.exe'),
                '--lock', str(lock), '--out', str(tmp_path / 'run'), env={'ANALOG_BASH': bash_stub})
    assert rc == 3 and o['code'] == 'wrong_device' and 'not the pinned r37.0.3' in o['text'], o   # got past the lock
    assert not lock.exists()


def test_live_lock_is_never_taken(pkg, tmp_path, bash_stub):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('analog v0.4.2-alpha try, pid %d, 2026-12-13 10:00:00\n' % os.getpid(),
                                encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--lock', str(lock), '--out', str(tmp_path / 'run'),
                env={'ANALOG_BASH': bash_stub})
    assert rc == 3 and o['code'] == 'busy' and (lock / 'owner').exists()


FAKE_ADB = r'''
import os, sys
a = sys.argv[1:]
if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        print('FAKE123\tdevice')
    sys.exit(0)
cmd = a[-1]
if 'ro.product.device' in cmd:
    print(os.environ.get('FAKE_MODEL', 'e3t_zv902'))
elif 'ro.build.version.incremental' in cmd:
    print(os.environ.get('FAKE_FW', '32055'))
else:
    open(sys.argv[0] + '.unexpected', 'a').write(' '.join(a) + '\n')
    sys.exit(1)
'''


@pytest.fixture
def fake_adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    tl = tmp_path / 'tasklist-empty.txt'
    tl.write_text('Image Name                     PID Session Name\n', encoding='utf-8')
    env = {'ANALOG_TEST_PINNED_ADB_SHA': hashlib.sha256(cmd.read_bytes()).hexdigest(),
           'ANALOG_TEST_TASKLIST': str(tl)}
    return cmd, py, env


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_expect_device_mismatch_refuses_before_any_change(pkg, tmp_path, bash_stub, fake_adb):
    cmd, py, env = fake_adb
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), '--label', 'panel-1', '--expect-device', 'OTHER9',
                env=dict(env, ANALOG_BASH=bash_stub))
    assert rc == 3 and o['code'] == 'wrong_device' and 'not the expected OTHER9' in o['text'], o
    assert o['label'] == 'panel-1' and o['firmware'] is None
    assert not Path(str(py) + '.unexpected').exists()      # nothing but the device list reached the fake adb
    assert not (tmp_path / 'lock').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_firmware_gate_is_01_00_1400_only(pkg, tmp_path, bash_stub, fake_adb):
    cmd, py, env = fake_adb
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), env=dict(env, FAKE_FW='38460', ANALOG_BASH=bash_stub))
    assert rc == 3 and o['code'] == 'wrong_device' and '01.00.1400' in o['text'], o
    assert o['firmware'] == '38460'
    assert not (tmp_path / 'lock').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_not_goggles3_refused(pkg, tmp_path, bash_stub, fake_adb):
    cmd, py, env = fake_adb
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), env=dict(env, FAKE_MODEL='something_else', ANALOG_BASH=bash_stub))
    assert rc == 3 and o['code'] == 'not_goggles3', o
    assert not (tmp_path / 'lock').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_expect_incremental_mismatch(pkg, tmp_path, bash_stub, fake_adb):
    cmd, py, env = fake_adb
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'), '--expect-incremental', '99999',
                env=dict(env, ANALOG_BASH=bash_stub))
    assert rc == 3 and o['code'] == 'wrong_device' and 'not the expected 99999' in o['text'], o
    assert not (tmp_path / 'lock').exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='the fake adb is a .cmd')
def test_assistant_running_refuses_try(pkg, tmp_path, bash_stub, fake_adb):
    cmd, py, env = fake_adb
    tl = tmp_path / 'tasklist.txt'
    tl.write_text('Image Name                     PID Session Name\nDJI Assistant 2.exe           1234 Console\n',
                  encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'try', '--accept-risk', '--adb', str(cmd), '--lock', str(tmp_path / 'lock'),
                '--out', str(tmp_path / 'run'),
                env=dict(env, ANALOG_TEST_TASKLIST=str(tl), ANALOG_BASH=bash_stub))
    assert rc == 3 and o['code'] == 'refused' and 'DJI Assistant 2' in o['text'], o
    assert not Path(str(py) + '.unexpected').exists()
    assert not (tmp_path / 'lock').exists()


def test_unlisted_code_refused(pkg, tmp_path):
    (pkg / 'stray.py').write_text('raise SystemExit(99)', encoding='utf-8')
    rc, o = run(pkg, tmp_path, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'stray.py' in o['text'], o


def test_changed_bin_refuses(pkg, tmp_path):
    (app_of(pkg) / 'bin' / 'radio_hook.bin').write_bytes(b'x')
    rc, o = run(pkg, tmp_path, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'radio_hook.bin' in o['text'], o


@pytest.mark.parametrize('flag, value', [
    ('--minutes', '0'), ('--minutes', '61'), ('--minutes', 'x'), ('--label', 'a b'),
    ('--expect-device', '-rf'), ('--expect-incremental', '38460x'), ('--expect-incremental', '1' * 13)])
def test_bad_arguments_are_usage(pkg, tmp_path, flag, value):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), 'status', '--json',
                        '--lock', str(tmp_path / 'lock'), flag + '=' + value], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 64 and r.stdout.strip() == '' and not (tmp_path / 'lock').exists()


def load_cli(tmp_path):
    os.environ['ANALOG_RUNS'] = str(tmp_path / 'runs')
    import importlib.util
    spec = importlib.util.spec_from_file_location('analog_cli_v04', ENTRY / 'analog_cli.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def last_json(capsys):
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_try_launches_the_session_and_records_it(monkeypatch, tmp_path, capsys):
    cli = load_cli(tmp_path)
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'find_bash', lambda: 'bash')
    monkeypatch.setattr(cli, 'pick_adb', lambda run, adb: 'adb')
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'bring_up_adb', lambda run, adb, g, service_mode=True: ['FAKE123'])
    monkeypatch.setattr(cli, 'adb_cmd',
                        lambda adb, *a, **k: (0, 'e3t_zv902') if 'ro.product.device' in a[-1] else (0, '32055'))
    launched = []
    monkeypatch.setattr(cli, 'launch_session',
                        lambda run, bash, adb, g, out, secs: launched.append((bash, adb, secs)))
    rc = cli.main(['try', '--json', '--accept-risk', '--lock', str(tmp_path / 'lock'),
                   '--out', str(tmp_path / 'run')])
    o = last_json(capsys)
    assert rc == 0 and o['code'] == 'done' and o['state'] == 'session_running', o
    assert launched == [('bash', 'adb', 300)]                    # the default 5 minutes, in seconds
    assert o['firmware'] == '32055'
    state = (tmp_path / 'runs' / 'last_run.state').read_text(encoding='utf-8')
    assert state.startswith('started ') and str(tmp_path / 'run') in state
    assert not (tmp_path / 'lock').exists()


def test_try_while_a_session_runs_is_busy(monkeypatch, tmp_path, capsys):
    cli = load_cli(tmp_path)
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'find_bash', lambda: 'bash')
    monkeypatch.setattr(cli, 'bash_alive', lambda bash, pid: True)
    runs = tmp_path / 'runs'
    runs.mkdir()
    old = tmp_path / 'old-run'
    old.mkdir()
    (old / '.child.pid').write_text('424242\n', encoding='utf-8')
    (runs / 'last_run.state').write_text('started %s\n' % old, encoding='utf-8')
    rc = cli.main(['try', '--json', '--accept-risk', '--lock', str(tmp_path / 'lock'),
                   '--out', str(tmp_path / 'run')])
    o = last_json(capsys)
    assert rc == 3 and o['code'] == 'busy' and o['state'] == 'session_running', o
    assert not (tmp_path / 'lock').exists()


def test_end_stops_a_running_session_from_here(monkeypatch, tmp_path, capsys):
    cli = load_cli(tmp_path)
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'find_bash', lambda: 'bash')
    monkeypatch.setattr(cli, 'bash_alive', lambda bash, pid: True)
    stopped = []
    monkeypatch.setattr(cli, 'stop_session', lambda run, bash, run_dir: stopped.append(run_dir) or 'stopped')
    runs = tmp_path / 'runs'
    runs.mkdir()
    old = tmp_path / 'old-run'
    old.mkdir()
    (old / '.child.pid').write_text('424242\n', encoding='utf-8')
    (runs / 'last_run.state').write_text('started %s\n' % old, encoding='utf-8')
    rc = cli.main(['end', '--json', '--accept-risk', '--lock', str(tmp_path / 'lock'),
                   '--out', str(tmp_path / 'run')])
    o = last_json(capsys)
    assert rc == 0 and o['ok'] and o['state'] == 'idle', o
    assert stopped == [str(old)]
    assert (runs / 'last_run.state').read_text(encoding='utf-8').startswith('finished 0 ')


@pytest.mark.parametrize('verb', ['status', 'end'])
def test_no_service_mode_is_accepted(pkg, tmp_path, verb):
    """Goggles Link passes --no-service-mode on every call (menu-cli/1); it must not be a usage error (exit 64)."""
    args = [verb, '--no-service-mode', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')]
    if verb != 'status':
        args.append('--accept-risk')
    rc, o = run(pkg, tmp_path, *args)
    assert rc == 0 and o['ok'] and o['state'] == 'idle' and o['protocol'] == 'menu-cli/1', o


def test_no_service_mode_never_starts_an_installer(monkeypatch, tmp_path, capsys):
    """try --no-service-mode with no adb device: needs_service_mode at once, no installer looked for or started."""
    cli = load_cli(tmp_path)
    monkeypatch.setattr(cli, 'check_sums', lambda f: [])
    monkeypatch.setattr(cli, 'unlisted_code', lambda f: [])
    monkeypatch.setattr(cli, 'find_bash', lambda: 'bash')
    monkeypatch.setattr(cli, 'pick_adb', lambda run, adb: 'adb')
    monkeypatch.setattr(cli, 'assistant_open', lambda: False)
    monkeypatch.setattr(cli, 'adb_devices', lambda adb: [])
    looked = []
    monkeypatch.setattr(cli, 'pick_ggl_setup', lambda explicit: looked.append(explicit))
    monkeypatch.setattr(cli, 'launch_session', lambda *a: looked.append('launched'))
    rc = cli.main(['try', '--json', '--accept-risk', '--no-service-mode', '--ggl-setup', str(tmp_path / 'x.exe'),
                   '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run')])
    o = last_json(capsys)
    assert rc == 3 and o['code'] == 'needs_service_mode' and not o['ok'], o
    assert looked == []
    assert not (tmp_path / 'lock').exists()