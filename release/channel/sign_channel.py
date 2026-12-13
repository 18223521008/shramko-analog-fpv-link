#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sign a new analog channel (contract 1) from channel-source.json.

    python -X utf8 -I release/channel/sign_channel.py release/channel/channel-source.json --out <folder>
        [--key <seed file>] [--serial N] [--zips <folder>]

What it does, in this order, and it stops at the first problem with nothing written:
1. reads the source (the human-edited list of versions) and checks every rule of contract 1 (channel_lib.validate);
2. the serial: --serial, or the published channel's serial + 1 (it must verify), or 1 when none is published yet;
3. downloads every zip that is not withdrawn from its zip_url (the published release asset, what the program will
   fetch) and checks size, sha256, safe member names and the entry file; --zips takes them from a folder instead,
   only for tests;
4. writes analog-channel.json (channel_lib.dump) and analog-channel.json.sig (64 raw bytes, Ed25519 over
   b"shramko-analog-channel/1\\n" + the file), then verifies the pair as a program would.
The key is a 32-byte Ed25519 seed whose public key is in channel_lib.TRUSTED. It never leaves this machine.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import channel_lib as cl  # noqa: E402

DEFAULT_KEY = Path.home() / '.secrets' / 'shramko-analog-manifest' / 'channel-mainpc.seed'
UA = {'User-Agent': 'shramko-analog-channel-signer'}


def fetch(url, limit):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise cl.ChannelError('%s: bigger than %d bytes' % (url, limit))
    return data


def published_serial():
    try:
        data = fetch(cl.RAW_URL, cl.MAX_FILE)
        sig = fetch(cl.RAW_URL + '.sig', 64)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 0
        raise
    doc, _ = cl.verify_bytes(data, sig)
    return doc['serial']


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source')
    ap.add_argument('--out', required=True)
    ap.add_argument('--key', default=str(DEFAULT_KEY))
    ap.add_argument('--serial', type=int)
    ap.add_argument('--zips', help='take the zips from this folder by file name (tests only)')
    ap.add_argument('--published', help='UTC time to write (tests only)')
    a = ap.parse_args(argv)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    try:
        seed = Path(a.key).read_bytes()
        cl._need(len(seed) == 32, 'the key file must hold a 32-byte seed')
        key = Ed25519PrivateKey.from_private_bytes(seed)
        pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        names = [n for n, h in cl.TRUSTED.items() if h == pub]
        cl._need(names, 'this key is not in channel_lib.TRUSTED: a program would refuse what it signs')
        src = json.loads(Path(a.source).read_text(encoding='utf-8'))
        src.pop('_note', None)
        serial = a.serial if a.serial is not None else published_serial() + 1
        doc = dict(src, type=cl.TYPE, contract=cl.CONTRACT, serial=serial,
                   published=a.published or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
        cl.validate(doc)
        for fw in doc['firmwares']:
            for v in fw['versions']:
                if v['status'] == 'withdrawn':
                    print('%s %s: withdrawn, zip not checked' % (fw['name'], v['version']))
                    continue
                name = v['zip_url'].rsplit('/', 1)[1]
                data = (Path(a.zips) / name).read_bytes() if a.zips else fetch(v['zip_url'], v['zip_size'])
                cl.check_zip(data, v)
                print('%s %s %s: zip %d bytes, sha256 and entry %s OK' % (fw['name'], v['version'], v['status'],
                                                                         len(data), v['entry']['path']))
        body = cl.dump(doc)
        sig = key.sign(cl.DOMAIN + body)
        got, signer = cl.verify_bytes(body, sig, min_serial=serial)
        cl._need(got == doc, 'the signed file does not read back as the same channel')
    except (cl.ChannelError, OSError, ValueError) as e:
        print('NOT SIGNED: %s' % e)
        return 1
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'analog-channel.json').write_bytes(body)
    (out / 'analog-channel.json.sig').write_bytes(sig)
    print('signed serial %d with %s: %s (%d bytes) and .sig' % (serial, signer, out / 'analog-channel.json',
                                                                len(body)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
