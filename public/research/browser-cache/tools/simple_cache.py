#!/usr/bin/env python3
"""Read Chromium Simple Cache `_0` files (Code Cache, Cache Storage, Shared Dictionary, Linux HTTP cache).

    SimpleFileHeader (24) | key | stream 1 | EOF (24) | stream 0 | [SHA-256(key)] | EOF (24)

Work backwards from the final EOF: its stream_size is stream 0's length. The first EOF's
stream_size field is not stream 1's length; stream 1 is whatever sits between the key and that EOF.

Usage: python3 simple_cache.py <dir-or-file> [--key TEXT] [--dump N] [--brief]
  --brief: one line per HTTP-cache entry: stored status, body bytes (stream 1), URL.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zlib
from pathlib import Path

HEADER_MAGIC = 0xFCFB6D1BA7725C30
EOF_MAGIC = 0xF4FA6F45970D41D8
FLAG_CRC, FLAG_KEY_SHA256 = 1, 2


def parse(path: Path) -> dict:
    raw = path.read_bytes()
    magic, version, key_len, key_hash = struct.unpack_from("<QIII", raw, 0)
    if magic != HEADER_MAGIC:
        raise ValueError("not a Simple Cache entry")
    key = raw[24:24 + key_len]
    end = len(raw) - 24
    m2, flags2, crc2, s0_len = struct.unpack_from("<QIII", raw, end)
    if m2 != EOF_MAGIC:
        raise ValueError("final EOF missing")
    sha_len = 32 if flags2 & FLAG_KEY_SHA256 else 0
    s0_at = end - sha_len - s0_len
    eof1 = s0_at - 24
    m1, flags1, crc1, _ = struct.unpack_from("<QIII", raw, eof1)
    if m1 != EOF_MAGIC:
        raise ValueError("first EOF missing")
    s1 = raw[24 + key_len:eof1]
    s0 = raw[s0_at:s0_at + s0_len]
    return {
        "file": path.name, "size": len(raw), "version": version, "key_len": key_len, "key_hash": key_hash,
        "key": key, "stream1_at": 24 + key_len, "stream1": s1, "eof1_at": eof1, "stream0_at": s0_at, "stream0": s0,
        "eof2_at": end, "crc1_ok": (not flags1 & FLAG_CRC) or zlib.crc32(s1) == crc1,
        "crc0_ok": (not flags2 & FLAG_CRC) or zlib.crc32(s0) == crc2,
        "key_sha_ok": (not sha_len) or raw[end - 32:end] == hashlib.sha256(key).digest(),
        "name_ok": path.name.split("_")[0] == f"{int.from_bytes(hashlib.sha1(key).digest()[:8], 'little'):016x}",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--key", default="")
    ap.add_argument("--dump", type=int, default=0, help="print the first N bytes of each stream")
    ap.add_argument("--brief", action="store_true", help="status, body size and URL, one line per entry")
    a = ap.parse_args()
    p = Path(a.path)
    files = sorted(p.rglob("*_0")) if p.is_dir() else [p]
    for f in files:
        try:
            e = parse(f)
        except Exception as ex:
            print(f"{f.name}: {ex}", file=sys.stderr)
            continue
        if a.key.encode() not in e["key"]:
            continue
        if a.brief:
            # stream 0 of an HTTP-cache entry holds the pickled response info; its raw
            # headers start with the status line ("HTTP/1.1 404") and are NUL-separated.
            at = e["stream0"].find(b"HTTP/")
            status = e["stream0"][at:].split(b"\0", 1)[0].split(b" ")[1].decode() if at >= 0 else "-"
            url = e["key"].rsplit(b" ", 1)[-1].decode("utf-8", "replace")
            print(f"{status:>3} {len(e['stream1']):>8}  {url}")
            continue
        print(f"{e['file']}  {e['size']} B  v{e['version']}  name_ok={e['name_ok']}  crc1={e['crc1_ok']} crc0={e['crc0_ok']} keysha={e['key_sha_ok']}")
        print(f"  key   {e['key'][:160]!r}")
        print(f"  stream1 @{e['stream1_at']:#x} {len(e['stream1'])} B   EOF1 @{e['eof1_at']:#x}   stream0 @{e['stream0_at']:#x} {len(e['stream0'])} B   EOF2 @{e['eof2_at']:#x}")
        if a.dump:
            print(f"  s1[:{a.dump}] {e['stream1'][:a.dump].hex(' ')}")
            print(f"  s0[:{a.dump}] {e['stream0'][:a.dump].hex(' ')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
