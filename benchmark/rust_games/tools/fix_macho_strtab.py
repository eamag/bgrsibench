#!/usr/bin/env python3
"""Re-align the string table of a macOS Python extension module so dyld will load it.

Python extension modules leave libpython symbols undefined (`-undefined dynamic_lookup`). With that flag the
current Apple linker (ld-27106) does not pad the indirect-symbol table, so when it has an odd number of entries
the string table starts at an offset that is 4 mod 8 and dyld refuses the file ("mis-aligned LINKEDIT string
pool"). This script removes the ad-hoc signature, inserts zero padding before the string table, fixes the
offsets, and signs the file again (ad hoc). Files that are already aligned are left untouched.

usage: fix_macho_strtab.py <file.so> [...]
"""

from __future__ import annotations

import struct
import subprocess
import sys

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
LC_SYMTAB = 0x2
LC_CODE_SIGNATURE = 0x1D


def _commands(buf: bytes):
    magic, _cpu, _sub, _ftype, ncmds, _size, _flags, _res = struct.unpack_from(
        "<IiiIIIII", buf, 0
    )
    if magic != MH_MAGIC_64:
        raise ValueError("not a 64-bit little-endian Mach-O file")
    off = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", buf, off)
        yield off, cmd, cmdsize
        off += cmdsize


def fix(path: str) -> bool:
    buf = bytearray(open(path, "rb").read())
    symtab = next(((o, c) for o, c, _ in _commands(buf) if c == LC_SYMTAB), None)
    if symtab is None:
        return False
    stroff = struct.unpack_from("<I", buf, symtab[0] + 16)[0]
    if stroff % 8 == 0:
        return False
    if any(c == LC_CODE_SIGNATURE for _, c, _ in _commands(buf)):
        subprocess.run(["codesign", "--remove-signature", path], check=True)
        buf = bytearray(open(path, "rb").read())
    sym_o = next(o for o, c, _ in _commands(buf) if c == LC_SYMTAB)
    symoff, nsyms, stroff, strsize = struct.unpack_from("<IIII", buf, sym_o + 8)
    if stroff + strsize != len(buf):
        raise ValueError(
            f"string table is not the last thing in the file ({stroff}+{strsize} != {len(buf)})"
        )
    pad = (8 - stroff % 8) % 8
    buf[stroff:stroff] = b"\0" * pad
    struct.pack_into("<I", buf, sym_o + 16, stroff + pad)
    for o, c, _ in _commands(buf):
        if c != LC_SEGMENT_64:
            continue
        name = bytes(buf[o + 8 : o + 24]).rstrip(b"\0")
        if name == b"__LINKEDIT":
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", buf, o + 24)
            filesize += pad
            page = 0x4000
            vmsize = max(vmsize, (filesize + page - 1) // page * page)
            struct.pack_into("<QQQQ", buf, o + 24, vmaddr, vmsize, fileoff, filesize)
    open(path, "wb").write(bytes(buf))
    subprocess.run(["codesign", "-f", "-s", "-", path], check=True, capture_output=True)
    return True


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"{p}: {'re-aligned and re-signed' if fix(p) else 'already aligned'}")
