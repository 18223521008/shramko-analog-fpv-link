# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of release/v0.5.1/analog_cli.py (no goggles): every way out prints one JSON line and changes
nothing. Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_v051.py"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.5.1'


def run(pkg, *args, env=None):
    r = subprocess.run([sys.executable, '-X', 'utf8', str(pkg / 'analog_cli.py'), *args, '--json'],
                       capture_output=True, text=True, timeout=60, env=env)
    last = r.stdout.strip().splitlines()[-1]
    return r.returncode, json.loads(last)


@pytest.fixture
def pkg(tmp_path):
    dst = tmp_path / 'v0.5.1'
    shutil.copytree(PKG, dst, ignore=shutil.ignore_patterns('runs', '__pycache__'))
    return dst


def test_write_needs_risk(pkg, tmp_path):
    rc, o = run(pkg, 'install', '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['ok'] is False and o['protocol'] == 'menu-cli/1'


def test_tampered_file_refuses(pkg, tmp_path):
    (pkg / 'README.md').write_text('changed', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered' and 'README.md' in o['text']
    assert not (tmp_path / 'lock').exists()


def test_tampered_bundle_refuses(pkg, tmp_path):
    z = pkg / 'menu/goggles-mods/dist-tinkerglass/tinkerglass-0.3.0-dev-f5042f0.zip'
    z.write_bytes(z.read_bytes() + b'x')
    rc, o = run(pkg, 'status', '--lock', str(tmp_path / 'lock'), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'tampered'


def test_busy_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    lock.mkdir()
    (lock / 'owner').write_text('someone else', encoding='utf-8')
    rc, o = run(pkg, 'status', '--lock', str(lock), '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'busy' and 'someone else' in o['text']
    assert (lock / 'owner').exists()        # never takes over or deletes another session's lock


def test_no_adb_refuses_and_frees_lock(pkg, tmp_path):
    lock = tmp_path / 'lock'
    rc, o = run(pkg, 'status', '--adb', str(tmp_path / 'no-adb.exe'), '--lock', str(lock),
                '--out', str(tmp_path / 'run'))
    assert rc == 3 and o['code'] == 'refused' and 'adb does not run' in o['text']
    assert not lock.exists()
    assert json.loads((tmp_path / 'run' / 'result.json').read_text(encoding='utf-8'))['code'] == 'refused'


def test_sums_cover_every_file():
    listed = {ln.split()[1].lstrip('*') for ln in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
              if ln.strip()}
    files = {str(p.relative_to(PKG)).replace('\\', '/') for p in PKG.rglob('*') if p.is_file()
             and p.name not in ('SHA256SUMS.txt', '.gitattributes') and 'runs' not in p.parts
             and '__pycache__' not in p.parts}
    assert files == listed


@pytest.mark.parametrize('verb', ['usb-off', 'usb-on'])
def test_usb_verbs_need_risk(pkg, tmp_path, verb):
    rc, o = run(pkg, verb, '--lock', str(tmp_path / 'lock'))
    assert rc == 2 and o['code'] == 'needs_risk' and o['tinkerglass_usb'] is None


def test_usb_summary():
    sys.path.insert(0, str(PKG / 'menu' / 'orchestrator'))
    from analog_menu import usb_summary
    armed = {'usb': {'enabled': True, 'active': False}, 'armed': True, 'disabled': False, 'ram': False}
    assert usb_summary(armed) == {'now': False, 'at_power_on': True}
    assert usb_summary(dict(armed, usb={'enabled': False, 'active': True})) == {'now': True, 'at_power_on': False}
    assert usb_summary(dict(armed, ram=True))['at_power_on'] is False       # a RAM try never starts at power-on
    assert usb_summary(dict(armed, armed=False))['at_power_on'] is False    # boot-off
    assert usb_summary(dict(armed, disabled=True))['at_power_on'] is False  # boot-never
    assert usb_summary(None) == {'now': None, 'at_power_on': False}
