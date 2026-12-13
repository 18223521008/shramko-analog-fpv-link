# SPDX-License-Identifier: AGPL-3.0-or-later
"""The analog channel, contract 1: its rules in one place, for sign_channel.py, verify_channel.py and the tests.

The channel tells Shramko Goggles Link which analog versions exist for which goggles firmware. It is a signed JSON
file on the `channel` branch of this repository (docs/goggles-link-contract.md). Anything a program does with it starts
from verify_bytes(): the signature over the bytes as fetched, then the JSON, then every rule below. Standard library
only, except the Ed25519 check, which needs the `cryptography` package here (the program has its own).
"""
import hashlib
import io
import json
import re
import zipfile

TYPE = 'shramko-analog-channel'
CONTRACT = 1
DOMAIN = b'shramko-analog-channel/1\n'     # signed: DOMAIN + the file's bytes (never the manifest's plain bytes)
REPO = 'AndriiShramko/shramko-analog-fpv-link'
ZIP_PREFIX = 'https://github.com/%s/releases/download/' % REPO
NOTES_PREFIX = 'https://github.com/%s/' % REPO
RAW_URL = 'https://raw.githubusercontent.com/%s/channel/analog-channel.json' % REPO
CDN_URL = 'https://cdn.jsdelivr.net/gh/%s@channel/analog-channel.json' % REPO
TRUSTED = {     # raw 32-byte Ed25519 public keys; one valid signature is enough. Another set means another contract.
    'mainpc-2026-12': 'e0ccf3d058580853d959675e989da6e4b1081f663fe6afdb6ba32a33be1a3071',
    'laptop-2026-12': 'a4e84f41879d8f2e76a616d1dd4efe615136be3a72c770658a84e0ff20b05400',
}
STATUSES = ('recommended', 'test', 'old', 'withdrawn')
MODES = ('temporary', 'permanent')
ENTRIES = {('python', 'menu-cli/1'), ('powershell', 'oneclick/1'), ('powershell', 'menu-cli/1')}
FIRMWARES = {'01.00.1400': '32055', '01.00.1600': '38460'}     # ro.build.version.incremental of each
MAX_FILE = 256 * 1024
TOP_KEYS = {'type', 'contract', 'serial', 'published', 'firmwares'}
FW_KEYS = {'name', 'incremental', 'versions'}
VERSION_KEYS = {'version', 'status', 'modes', 'colour', 'zip_url', 'zip_size', 'zip_sha256', 'entry',
                'min_ggl_version', 'headline', 'status_text', 'limits', 'notes_url'}
ENTRY_KEYS = {'kind', 'path', 'protocol'}


class ChannelError(Exception):
    pass


def _need(cond, text):
    if not cond:
        raise ChannelError(text)


def _text(v, cap, where):
    _need(isinstance(v, str) and 0 < len(v) <= cap and not re.search(r'[\x00-\x08\x0b-\x1f\x7f]', v),
          '%s: text of 1 to %d characters without control characters' % (where, cap))


def _safe_rel(path):
    """A path inside a zip that unpacks inside its folder: no absolute path, drive, backslash or '..'."""
    return (isinstance(path, str) and path and not path.startswith('/') and '\\' not in path and ':' not in path
            and all(p not in ('', '.', '..') for p in path.split('/')))


def validate(doc):
    """Every rule of contract 1 on a parsed channel. Raises ChannelError with the first broken rule."""
    _need(isinstance(doc, dict), 'the channel is not a JSON object')
    _need(set(doc) == TOP_KEYS, 'top-level keys must be exactly %s' % sorted(TOP_KEYS))
    _need(doc['type'] == TYPE, 'type must be %s' % TYPE)
    _need(doc['contract'] == CONTRACT and type(doc['contract']) is int, 'contract must be %d' % CONTRACT)
    _need(type(doc['serial']) is int and 1 <= doc['serial'] < 2 ** 53, 'serial must be a whole number from 1')
    _need(isinstance(doc['published'], str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', doc['published']),
          'published must be UTC like 2026-12-13T15:00:00Z')
    fws = doc['firmwares']
    _need(isinstance(fws, list) and fws, 'firmwares must be a non-empty list')
    seen_fw = set()
    for fw in fws:
        _need(isinstance(fw, dict) and set(fw) == FW_KEYS, 'each firmware has exactly %s' % sorted(FW_KEYS))
        name = fw['name']
        _need(FIRMWARES.get(name) == fw['incremental'], 'firmware %r: name and incremental must be one of %s'
              % (name, FIRMWARES))
        _need(name not in seen_fw, 'firmware %s is listed twice' % name)
        seen_fw.add(name)
        vs = fw['versions']
        _need(isinstance(vs, list) and vs, '%s: versions must be a non-empty list' % name)
        _need(any(v.get('status') == 'recommended' for v in vs if isinstance(v, dict)),
              '%s: at least one version must be recommended' % name)
        seen_v = set()
        for v in vs:
            where = '%s %s' % (name, v.get('version') if isinstance(v, dict) else '?')
            _need(isinstance(v, dict) and set(v) == VERSION_KEYS, '%s: each version has exactly %s'
                  % (where, sorted(VERSION_KEYS)))
            _need(isinstance(v['version'], str) and re.fullmatch(r'v\d+\.\d+\.\d+(-[a-z0-9.]+)?', v['version']),
                  '%s: version like v0.5.1-alpha' % where)
            _need(v['version'] not in seen_v, '%s: listed twice' % where)
            seen_v.add(v['version'])
            _need(v['status'] in STATUSES, '%s: status must be one of %s' % (where, STATUSES))
            m = v['modes']
            _need(isinstance(m, list) and m and len(set(m)) == len(m) and all(x in MODES for x in m),
                  '%s: modes must be a list of %s' % (where, MODES))
            _need(type(v['colour']) is bool, '%s: colour must be true or false' % where)
            url = v['zip_url']
            _need(isinstance(url, str) and url.startswith(ZIP_PREFIX) and url.endswith('.zip')
                  and _safe_rel(url[len(ZIP_PREFIX):]) and re.fullmatch(r'[A-Za-z0-9._/-]+', url[len(ZIP_PREFIX):]),
                  '%s: zip_url must start with %s' % (where, ZIP_PREFIX))
            _need(type(v['zip_size']) is int and 0 < v['zip_size'] <= 512 * 1024 * 1024, '%s: zip_size' % where)
            _need(isinstance(v['zip_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', v['zip_sha256']),
                  '%s: zip_sha256 must be 64 lowercase hex digits' % where)
            e = v['entry']
            _need(isinstance(e, dict) and set(e) == ENTRY_KEYS and (e['kind'], e['protocol']) in ENTRIES
                  and _safe_rel(e['path']), '%s: entry must be one of %s with a safe path' % (where, sorted(ENTRIES)))
            _need(isinstance(v['min_ggl_version'], str) and re.fullmatch(r'\d+\.\d+\.\d+', v['min_ggl_version']),
                  '%s: min_ggl_version like 1.7.1' % where)
            _text(v['headline'], 120, where + ' headline')
            _text(v['status_text'], 300, where + ' status_text')
            lim = v['limits']
            _need(isinstance(lim, list) and len(lim) <= 6, '%s: limits is a list of up to 6 lines' % where)
            for i, line in enumerate(lim):
                _text(line, 200, '%s limits[%d]' % (where, i))
            _need(isinstance(v['notes_url'], str) and v['notes_url'].startswith(NOTES_PREFIX)
                  and re.fullmatch(r'[A-Za-z0-9._/#%?=&-]+', v['notes_url'][len('https://'):]),
                  '%s: notes_url must start with %s' % (where, NOTES_PREFIX))
    return doc


def dump(doc):
    """The exact bytes that are signed and published: ASCII, one-space indent, the keys in a fixed order."""
    return (json.dumps(doc, indent=1, ensure_ascii=True, sort_keys=True) + '\n').encode('ascii')


def verify_signature(data, sig, trusted=None):
    """The name of the key whose signature over DOMAIN + data is valid, or None."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not isinstance(sig, (bytes, bytearray)) or len(sig) != 64:
        return None
    for name, hexkey in sorted((trusted or TRUSTED).items()):
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(hexkey)).verify(bytes(sig), DOMAIN + data)
            return name
        except InvalidSignature:
            continue
    return None


def verify_bytes(data, sig, trusted=None, min_serial=0):
    """What a program does with a fetched channel: size, signature over the bytes as fetched, then parse, then rules,
    then the serial against the highest one it has seen. Returns (doc, key name)."""
    _need(isinstance(data, (bytes, bytearray)) and 0 < len(data) <= MAX_FILE, 'channel file empty or too big')
    key = verify_signature(bytes(data), sig, trusted)
    _need(key is not None, 'no trusted key signed these bytes')
    try:
        doc = json.loads(bytes(data).decode('ascii'))
    except (UnicodeDecodeError, ValueError) as e:
        raise ChannelError('signed but not ASCII JSON: %s' % e) from None
    validate(doc)
    _need(doc['serial'] >= min_serial, 'serial %d is lower than %d seen before: an old channel' % (doc['serial'],
                                                                                                  min_serial))
    return doc, key


def check_zip(data, version):
    """A downloaded zip against its channel entry: size, sha256, every member safe, the entry file there."""
    where = version['version']
    _need(len(data) == version['zip_size'], '%s: size %d, the channel says %d' % (where, len(data),
                                                                                version['zip_size']))
    got = hashlib.sha256(data).hexdigest()
    _need(got == version['zip_sha256'], '%s: sha256 %s, the channel says %s' % (where, got, version['zip_sha256']))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set()
        for info in z.infolist():
            _need(_safe_rel(info.filename.rstrip('/')), '%s: unsafe member %r' % (where, info.filename))
            kind = (info.external_attr >> 16) & 0o170000
            _need(kind in (0, 0o100000, 0o040000), '%s: member %r is not a plain file or folder' % (where,
                                                                                                    info.filename))
            names.add(info.filename)
        _need(version['entry']['path'] in names, '%s: entry %s is not in the zip' % (where, version['entry']['path']))
    return got
