#!/usr/bin/env python3
"""Static Drive image: store a file as a picture of static, and get it back."""
import argparse, hashlib, math, os, struct, sys, zlib

from static_video import seal, unseal

MAGIC = b"SDIM"


def scramble(data):
    """Make any data look like static (this is not encryption). Running it twice undoes it."""
    out = bytearray()
    for i in range(0, len(data), 65536):
        part = data[i:i + 65536]
        pad = hashlib.shake_256(b"static" + struct.pack(">I", i >> 16)).digest(len(part))
        out += (int.from_bytes(part, "big") ^ int.from_bytes(pad, "big")).to_bytes(len(part), "big")
    return bytes(out)


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def encode(src, dst, phrase):
    name = os.path.basename(src).encode()[-200:]
    with open(src, "rb") as f:
        data = bytes([len(name)]) + name + f.read()
    if phrase:
        data = seal(data, phrase)
    data = MAGIC + struct.pack(">QI", len(data), zlib.crc32(data)) + data
    side = math.isqrt((len(data) - 1) // 3) + 1
    row = side * 3
    pixels = scramble(data + os.urandom(side * row - len(data)))
    lines = b"".join(b"\0" + pixels[i:i + row] for i in range(0, len(pixels), row))
    with open(dst, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(lines, 1)) + chunk(b"IEND", b""))
    print(f"wrote {dst} ({side}x{side})")


def read_pixels(path):
    with open(path, "rb") as f:
        png = f.read()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    at, idat, side = 8, [], 0
    while at < len(png):
        size = struct.unpack(">I", png[at:at + 4])[0]
        kind, body = png[at + 4:at + 8], png[at + 8:at + 8 + size]
        if kind == b"IHDR":
            side = struct.unpack(">I", body[:4])[0]
            assert body[8:] == bytes([8, 2, 0, 0, 0])
        elif kind == b"IDAT":
            idat.append(body)
        at += size + 12
    lines = zlib.decompress(b"".join(idat))
    step = side * 3 + 1
    assert not any(lines[::step])
    return b"".join(lines[i + 1:i + step] for i in range(0, len(lines), step))


def decode(src, outdir, phrase):
    try:
        data = scramble(read_pixels(src))
        magic, size, crc = struct.unpack(">4sQI", data[:16])
        data = data[16:16 + size]
        assert magic == MAGIC and len(data) == size and zlib.crc32(data) == crc
    except (AssertionError, struct.error, zlib.error):
        sys.exit("cannot read this picture; it must be the original PNG, not edited or re-saved")
    data = unseal(data, phrase, src)
    name = data[1:1 + data[0]].decode(errors="replace")
    name = os.path.basename(name.replace("\\", "/")) or "recovered.bin"
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, name)
    if os.path.exists(out):
        sys.exit(f"{out} already exists; choose another folder with -o")
    with open(out, "wb") as f:
        f.write(data[1 + data[0]:])
    print(f"wrote {out}")
    if getattr(unseal, "failed", False):
        sys.exit("error: wrong passphrase; the file written is junk")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["encode", "decode"])
    ap.add_argument("input")
    ap.add_argument("-o", "--output", help="picture name (encode) or folder (decode)")
    ap.add_argument("-p", "--passphrase", help="encrypt (encode) or unlock (decode)")
    a = ap.parse_args()
    if a.mode == "encode":
        encode(a.input, a.output or a.input + ".png", a.passphrase)
    else:
        decode(a.input, a.output or "recovered", a.passphrase)
