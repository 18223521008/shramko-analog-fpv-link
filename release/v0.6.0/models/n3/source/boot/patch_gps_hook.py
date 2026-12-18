"""Add (or remove) the N3 auto-start hook in your own copy of /vendor/lib64/gps.default.so.

dji_sys loads gps.default.so once at boot. This turns its DT_SONAME entry into DT_NEEDED "/vendor/b.so", so the
dynamic linker also loads the tiny b.so starter, which runs /vendor/odji_boot.sh once per boot. Only 14 bytes
change and the file size stays the same. Only the known stock file for N3 fw 01.00.0900 (build 29024) is accepted.

Usage:
  python patch_gps_hook.py add    STOCK_IN  PATCHED_OUT
  python patch_gps_hook.py remove PATCHED_IN STOCK_OUT
"""
import hashlib
import struct
import sys

STOCK_MD5 = "3d16501de7a4ed0d7232eb4611dccd03"
PATCHED_MD5 = "18512db0aee96d3ad6d94292423e35f3"
DT_NEEDED, DT_SONAME, DT_STRTAB = 1, 14, 5
OLD = b"gps.default.so\x00"
NEW = b"/vendor/b.so\x00\x00\x00"


def dynamic(buf: bytes):
    """Yield (offset, tag, value) for each entry of the PT_DYNAMIC segment."""
    phoff, = struct.unpack_from("<Q", buf, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", buf, 0x36)
    for i in range(phnum):
        p = phoff + i * phentsize
        ptype, = struct.unpack_from("<I", buf, p)
        if ptype == 2:  # PT_DYNAMIC
            off, = struct.unpack_from("<Q", buf, p + 8)
            size, = struct.unpack_from("<Q", buf, p + 32)
            for e in range(off, off + size, 16):
                tag, val = struct.unpack_from("<qQ", buf, e)
                yield e, tag, val
                if tag == 0:
                    return


def vaddr_to_off(buf: bytes, vaddr: int) -> int:
    """Map a virtual address to a file offset using the PT_LOAD segments."""
    phoff, = struct.unpack_from("<Q", buf, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", buf, 0x36)
    for i in range(phnum):
        p = phoff + i * phentsize
        ptype, = struct.unpack_from("<I", buf, p)
        if ptype == 1:
            off, va, _, fsz = struct.unpack_from("<QQQQ", buf, p + 8)
            if va <= vaddr < va + fsz:
                return off + vaddr - va
    raise SystemExit("address not in any PT_LOAD segment")


def swap(buf: bytearray, tag_from: int, tag_to: int, s_from: bytes, s_to: bytes) -> None:
    strtab = next(v for _, t, v in dynamic(buf) if t == DT_STRTAB)
    hits = [(e, v) for e, t, v in dynamic(buf) if t == tag_from and
            buf[vaddr_to_off(buf, strtab) + v:vaddr_to_off(buf, strtab) + v + len(s_from)] == s_from]
    if len(hits) != 1:
        raise SystemExit(f"expected exactly one matching entry, found {len(hits)}")
    e, v = hits[0]
    s = vaddr_to_off(buf, strtab) + v
    buf[s:s + len(s_to)] = s_to
    struct.pack_into("<q", buf, e, tag_to)


def main(argv: list[str]) -> int:
    if len(argv) != 4 or argv[1] not in ("add", "remove"):
        print(__doc__)
        return 2
    mode, src, dst = argv[1:]
    buf = bytearray(open(src, "rb").read())
    md5 = hashlib.md5(buf).hexdigest()
    want_in, want_out = (STOCK_MD5, PATCHED_MD5) if mode == "add" else (PATCHED_MD5, STOCK_MD5)
    if md5 != want_in:
        raise SystemExit(f"input md5 {md5} is not the expected {want_in}: wrong firmware or file, not touching it")
    if mode == "add":
        swap(buf, DT_SONAME, DT_NEEDED, OLD, NEW)
    else:
        swap(buf, DT_NEEDED, DT_SONAME, NEW, OLD)
    if hashlib.md5(buf).hexdigest() != want_out:
        raise SystemExit("result md5 does not match the known-good file: not writing")
    open(dst, "wb").write(buf)
    print(f"{mode}: wrote {dst} (md5 {want_out})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
